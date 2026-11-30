/**
 * TwinScene：three.js 场景控制器。
 *
 * 职责边界：
 *   - 只做"渲染 + 插值"，不持有业务真相；真相永远来自 SSE 推来的 state。
 *   - React 侧只管把最新 state 丢进来（setState），场景自己决定怎么补间。
 */
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { CSS2DObject, CSS2DRenderer } from 'three/examples/jsm/renderers/CSS2DRenderer.js'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js'
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js'
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js'

import type { TwinState } from '../types'
import {
  CANOPY_Y, CAR_Z, CHARGER_X, CHARGER_Z, ENTRY_X, EXIT_X, EXIT_LANE_Z, LANE_Z, QUEUE_Z,
  buildBess, buildCanopy, buildCar, buildCharger, buildFlow, buildGround,
  buildSign, buildTransformer, buildTree, updateFlow,
  type CarRefs, type ChargerRefs, type FlowRefs, type SignRefs,
} from './props'

/** 车位中心 = 桩位往左 2.5 m（桩是岛式的，立在两车之间） */
const BAY_X = CHARGER_X.map((x) => x - 2.5)
const QUEUE_GAP = 6.0
const QUEUE_HEAD_X = 16.5
/** 与后端 config.PLUG_DELAY_S 对齐：派桩到插枪的虚拟秒数 */
const PLUG_DELAY_S = 150

type CarPhase = 'queue' | 'merge' | 'park' | 'exit'

interface CarEntry {
  refs: CarRefs
  plate: string
  phase: CarPhase
  curve: THREE.CatmullRomCurve3 | null
  t: number
  speed: number
  len: number
  target: THREE.Vector3
  pendingBay: number | null
  reverse: boolean
  nextPts: THREE.Vector3[] | null
  exitPending: boolean
  direct: boolean
  /** 是否按"起步慢—中间快—收尾慢"的速度曲线走（出站用，并线不用，并线要卡插枪时刻） */
  profiled: boolean
}

export class TwinScene {
  private container: HTMLElement
  private renderer: THREE.WebGLRenderer
  private labelRenderer: CSS2DRenderer
  private scene = new THREE.Scene()
  private camera: THREE.PerspectiveCamera
  private controls: OrbitControls
  private composer: EffectComposer
  private clock = new THREE.Clock()
  private raf = 0
  private disposed = false
  private ro?: ResizeObserver

  private sun: THREE.DirectionalLight
  private hemi: THREE.HemisphereLight
  private sky: { mesh: THREE.Mesh; mat: THREE.ShaderMaterial }
  private canopyMat: THREE.MeshStandardMaterial
  private bessSoc: THREE.Mesh
  private bessSocMat: THREE.MeshBasicMaterial
  private chargers: ChargerRefs[] = []
  private flows: FlowRefs[] = []
  private cars = new Map<string, CarEntry>()
  private carRoot = new THREE.Group()

  private target: TwinState | null = null
  private lastState: TwinState | null = null
  private userMoved = false
  private sign!: SignRefs
  /** 1=白天，0=夜里；驱动立牌发光强度 */
  private dayFactor = 1
  private labelEls: { pv: HTMLDivElement; bess: HTMLDivElement; tx: HTMLDivElement } | null = null
  private focusTarget: THREE.Vector3 | null = null
  private focusCamera: THREE.Vector3 | null = null
  private focusRing: THREE.Mesh | null = null
  private focusUntil = 0

  constructor(container: HTMLElement) {
    this.container = container
    const w = container.clientWidth || 1280
    const h = container.clientHeight || 720

    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    this.renderer.setSize(w, h)
    this.renderer.shadowMap.enabled = true
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping
    this.renderer.toneMappingExposure = 1.32
    this.renderer.domElement.style.display = 'block'
    container.appendChild(this.renderer.domElement)

    this.labelRenderer = new CSS2DRenderer()
    this.labelRenderer.setSize(w, h)
    const ls = this.labelRenderer.domElement.style
    ls.position = 'absolute'
    ls.inset = '0'
    ls.pointerEvents = 'none'
    container.appendChild(this.labelRenderer.domElement)

    this.camera = new THREE.PerspectiveCamera(45, w / h, 0.5, 400)
    this.camera.position.set(7, 16, 40)

    this.controls = new OrbitControls(this.camera, this.renderer.domElement)
    this.controls.target.set(0, 3.4, 0)
    this.controls.addEventListener('start', () => {
      this.userMoved = true
      this.focusTarget = null
      this.focusCamera = null
    })
    this.controls.enableDamping = true
    this.controls.dampingFactor = 0.06
    this.controls.maxPolarAngle = Math.PI * 0.46
    this.controls.minDistance = 8
    this.controls.maxDistance = 90
    this.controls.enablePan = true
    this.controls.update()

    // 环境光照贴图：没有它，金属材质会一片死黑
    const pmrem = new THREE.PMREMGenerator(this.renderer)
    this.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture
    this.scene.environmentIntensity = 0.35
    pmrem.dispose()

    this.scene.fog = new THREE.Fog(0x0a0a0a, 90, 210)

    this.hemi = new THREE.HemisphereLight(0x9cc4ff, 0x11161c, 0.5)
    this.scene.add(this.hemi)

    this.sun = new THREE.DirectionalLight(0xfff2df, 2.2)
    this.sun.position.set(28, 40, 24)
    this.sun.castShadow = true
    this.sun.shadow.mapSize.set(2048, 2048)
    const sc = this.sun.shadow.camera as THREE.OrthographicCamera
    sc.left = -48
    sc.right = 48
    sc.top = 42
    sc.bottom = -42
    sc.near = 1
    sc.far = 140
    this.sun.shadow.bias = -0.0008
    this.scene.add(this.sun)

    // ---- 天空穹顶（渐变）
    this.sky = makeSkyDome()
    this.scene.add(this.sky.mesh)
    this.scene.background = null

    // ---- 场地
    const outer = new THREE.Mesh(
      new THREE.PlaneGeometry(420, 420),
      new THREE.MeshStandardMaterial({ color: 0x0b0f14, roughness: 1 }),
    )
    outer.rotation.x = -Math.PI / 2
    outer.position.y = -0.04
    this.scene.add(outer)
    this.scene.add(buildGround(84, 46))

    // ---- 光伏车棚
    const canopy = buildCanopy()
    this.canopyMat = canopy.panelMat
    this.scene.add(canopy.group)
    this.scene.add(this.makeLabel('光伏车棚 200 kWp', 0, CANOPY_Y + 1.4, -12.6))

    // ---- 储能
    const bess = buildBess()
    this.bessSoc = bess.socBar
    this.bessSocMat = bess.socMat
    this.scene.add(bess.group)
    this.scene.add(this.makeLabel('储能 2×215 kWh', -19.5, 4.9, 4.2))

    // ---- 箱变
    this.scene.add(buildTransformer())
    this.scene.add(this.makeLabel('箱变 800 kVA', 19.5, 4.8, 2.5))

    // ---- 绿化
    const trees: [number, number, number][] = [
      [-29, -7, 1.05], [-30, 2, 0.9], [-26, 16, 1.0],
      [27.5, -6, 0.95], [28, 9.5, 1.05], [-19, 18.5, 0.85],
    ]
    for (const [x, z, s] of trees) {
      const t = buildTree(s)
      t.position.set(x, 0, z)
      t.rotation.y = x * 0.7
      this.scene.add(t)
    }

    // ---- 站前立牌
    this.sign = buildSign('光储充一体电站')
    this.sign.group.scale.setScalar(1.3)
    this.sign.group.position.set(9.5, 0, 22.0)
    this.sign.group.rotation.y = -0.12
    this.scene.add(this.sign.group)

    // ---- 充电桩
    CHARGER_X.forEach((x) => {
      const c = buildCharger(x, CHARGER_Z)
      this.chargers.push(c)
      this.scene.add(c.group)
    })

    // ---- 能量流
    this.scene.add(this.buildFlows())
    this.scene.add(this.carRoot)

    // ---- 后期
    this.composer = new EffectComposer(this.renderer)
    this.composer.addPass(new RenderPass(this.scene, this.camera))
    const bloom = new UnrealBloomPass(new THREE.Vector2(w, h), 0.55, 0.6, 0.86)
    this.composer.addPass(bloom)
    this.composer.addPass(new OutputPass())
    this.composer.setSize(w, h)

    this.ro = new ResizeObserver(() => this.resize())
    this.ro.observe(container)
    ;(window as unknown as Record<string, unknown>).__twin = this
    this.animate()
  }

  /* ---------------------------------------------------------------- 标签 */
  private makeLabel(text: string, x: number, y: number, z: number) {
    const div = document.createElement('div')
    div.className = 'scene-label'
    div.textContent = text
    const obj = new CSS2DObject(div)
    obj.position.set(x, y, z)
    return obj
  }

  /* ---------------------------------------------------------------- 能量流 */
  private buildFlows(): THREE.Group {
    const g = new THREE.Group()

    const defs: { pts: [number, number, number][]; color: string }[] = [
      { pts: [[0, CANOPY_Y - 0.4, -9.4], [0, 3.9, -5], [0, 3.4, -1.2], [0, 3.1, 0]], color: '#c9a04a' },
      { pts: [[17.4, 3.1, 2.5], [13, 3.2, 1.6], [7, 3.2, 0.6], [0.4, 3.1, 0]], color: '#9a9a94' },
      { pts: [[-16.7, 3.1, 5.0], [-13, 3.2, 3.0], [-7, 3.2, 1.0], [-0.4, 3.1, 0]], color: '#7fae94' },
      { pts: [[0, 3.0, 0.2], [0, 2.7, 2.6], [0, 2.4, CHARGER_Z - 0.4]], color: '#d8d8d2' },
    ]
    for (const d of defs) {
      const f = buildFlow(d.pts, d.color)
      this.flows.push(f)
      g.add(f.points)

      // 静态光缆：让"能量网络"在没粒子时也看得见
      const tube = new THREE.Mesh(
        new THREE.TubeGeometry(f.curve, 48, 0.045, 6, false),
        new THREE.MeshBasicMaterial({
          color: new THREE.Color(d.color), transparent: true, opacity: 0.22,
          blending: THREE.AdditiveBlending, depthWrite: false,
        }),
      )
      g.add(tube)
    }

    // 汇流点
    const hub = new THREE.Mesh(
      new THREE.SphereGeometry(0.26, 16, 12),
      new THREE.MeshBasicMaterial({ color: '#c8c8c2' }),
    )
    hub.position.set(0, 3.05, 0)
    g.add(hub)

    // 到 6 个桩的静态支路
    const spurMat = new THREE.MeshBasicMaterial({ color: '#9a9a94', transparent: true, opacity: 0.3 })
    for (const x of CHARGER_X) {
      const curve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(0, 2.4, CHARGER_Z - 0.4),
        new THREE.Vector3(x * 0.5, 2.3, CHARGER_Z - 0.2),
        new THREE.Vector3(x, 2.0, CHARGER_Z),
      ])
      const tube = new THREE.Mesh(new THREE.TubeGeometry(curve, 24, 0.035, 6, false), spurMat)
      g.add(tube)
    }
    return g
  }

  /* ---------------------------------------------------------------- 状态入口 */
  setState(s: TwinState) {
    this.target = s
    this.syncCars(s)
    this.applyStats(s)
  }

  private applyStats(s: TwinState) {
    const pvRatio = Math.min(1, s.pv.p / Math.max(1, s.pv.kwp))
    this.canopyMat.emissiveIntensity = 0.02 + pvRatio * 0.16

    // SOC 灯带高度
    const h = Math.max(0.05, s.bess.soc) * 2.0
    this.bessSoc.scale.y = h / 1.6
    this.bessSoc.position.y = 0.35 + (h / 2)

    // 桩屏幕与光环
    s.chargers.forEach((c, i) => {
      const refs = this.chargers[i]
      if (!refs) return
      const charging = c.state === 'charging'
      refs.screenMat.color.set(charging ? '#3f8f63' : c.state === 'done' ? '#b8862b' : '#8a8a84')
      refs.ringMat.color.set(charging ? '#3f8f63' : c.state === 'done' ? '#b8862b' : '#9a9a94')
      refs.ringMat.opacity = charging ? 0.45 + 0.45 * Math.abs(Math.sin(performance.now() / 400)) : 0.5
      refs.lightMat.opacity = charging ? 0.12 : 0
      refs.lightMat.color.set('#3f8f63')
    })

    // 能量流速度与方向
    const speedOf = (p: number, scale: number) =>
      Math.sign(p) * Math.min(4.2, Math.sqrt(Math.abs(p) / scale))
    updateFlow(this.flows[0], speedOf(s.pv.p, 90), this.lastDt)
    updateFlow(this.flows[1], speedOf(s.station.p_grid, 110), this.lastDt)
    updateFlow(this.flows[2], speedOf(-s.bess.p, 60), this.lastDt)
    updateFlow(this.flows[3], speedOf(s.ev.p, 90), this.lastDt)

    this.flows[1].mat.color.set(s.station.p_grid >= 0 ? '#9a9a94' : '#7fae94')
    this.flows[2].mat.color.set('#7fae94')
  }

  /* ---------------------------------------------------------------- 车辆 */
  /** 排队车道上的第 i 个车位（0 是队头，最靠近充电区） */
  private queueSlot(i: number) {
    return new THREE.Vector3(QUEUE_HEAD_X + i * QUEUE_GAP, 0, QUEUE_Z)
  }

  private spawnCar(plate: string, color: string, code: string, at: THREE.Vector3,
                   direct = false): CarEntry {
    const refs = buildCar(color, code)
    refs.group.position.copy(at)
    refs.group.rotation.y = Math.PI / 2      // 车头朝 -x，沿排队方向
    this.carRoot.add(refs.group)
    const entry: CarEntry = {
      refs, plate, phase: 'queue', curve: null, t: 0, speed: 8.0, len: 1,
      target: at.clone(), pendingBay: null, reverse: false, nextPts: null,
      exitPending: false, direct, profiled: false,
    }
    this.cars.set(plate, entry)
    return entry
  }

  private syncCars(s: TwinState) {
    const queue = s.ev.queue_list ?? []
    const sessions = new Map<string, {
      bay: number; color: string; code: string; status: string
    }>()
    s.chargers.forEach((c, i) => {
      if (!c.session) return
      sessions.set(c.session.plate, {
        bay: i,
        color: c.session.color || '#c9d3de',
        code: c.session.model_code || 'TESLA-M3',
        status: c.session.status || 'charging',
      })
    })

    // 1) 排队车辆：场上只保留队头这一辆；车上已经有人在动就先不生成
    const head = queue[0]
    if (head && !this.cars.has(head.plate) && !this.queueLaneBusy()) {
      const busy = [...this.cars.values()].some(
        (e) => e.refs.group.position.z > LANE_Z + 1.2)
      if (!busy) {
        this.spawnCar(head.plate, head.color, head.model_code,
          new THREE.Vector3(this.freeSpawnX(), 0, QUEUE_Z))
      }
    }

    // 2) 已经分到桩的车
    for (const [plate, info] of sessions) {
      let e = this.cars.get(plate)
      if (!e) {
        const bayX = BAY_X[info.bay] ?? 0
        const bayPoint = new THREE.Vector3(bayX, 0, CAR_Z)
        // 车位本身是否空着（车长 5 m 出头，留 6 m 余量才算真的空出来）
        const bayEmpty = [...this.cars.values()].every(
          (o) => o.refs.group.position.distanceTo(bayPoint) > 6.0)
        const laneClear = !this.queueLaneBusy()

        if (info.status === 'arriving' && laneClear && this.bayFree(info.bay, plate)) {
          // 进站车道和车位都空着：开进来
          this.clearPlaceholder()
          e = this.spawnCar(plate, info.color, info.code,
            new THREE.Vector3(this.freeSpawnX(), 0, QUEUE_Z), true)
        } else if (bayEmpty) {
          // 车道上还有车 / 已经充上了：直接摆进车位
          e = this.spawnParked(plate, info.color, info.code, info.bay)
        } else {
          // 车位确实被占着：先开进来在通道上等（进场车前先把排队占位车撤掉）
          this.clearPlaceholder()
          e = this.spawnCar(plate, info.color, info.code,
            new THREE.Vector3(this.freeSpawnX(), 0, QUEUE_Z), true)
        }
      }
      if (e.phase === 'queue' && e.pendingBay === null) e.pendingBay = info.bay
    }

    // 3) 排队车对齐到队头（已经派到桩的车保持原位等放行，不参与占位）
    for (const [, e] of this.cars) {
      if (e.phase === 'queue' && !e.direct && e.pendingBay === null) {
        e.target.set(QUEUE_HEAD_X, 0, QUEUE_Z)
      }
    }

    // 兜底：场上最多只留一个"纯排队"占位车，其余直接移除（它们只是队列的显示替身）
    let placeholder: string | null = null
    const extra: string[] = []
    for (const [plate, e] of this.cars) {
      if (e.phase !== 'queue' || e.direct || e.pendingBay !== null) continue
      if (placeholder === null) placeholder = plate
      else extra.push(plate)
    }
    extra.forEach((p) => this.removeCar(p))

    // 4) 没单了 → 走人；但还没停进车位的，等停好再走，不然会"刚到就掉头"
    for (const [plate, e] of this.cars) {
      if (e.phase === 'exit') continue
      if (sessions.has(plate) || queue.some((q) => q.plate === plate)) continue
      if (e.phase === 'park') e.exitPending = true
      else if (e.phase === 'merge') e.exitPending = true
      else if (e.phase === 'queue') this.removeCar(plate)
    }
  }

  /** 出站车道和车位前的通道是共用的：同一时间只放一辆车离站 */
  private tryStartExit(e: CarEntry): boolean {
    for (const [p, o] of this.cars) {
      if (p === e.plate) continue
      if (o.phase === 'exit') return false
    }
    this.startExit(e)
    return true
  }

  /** 已经在充电的车：直接摆进车位，不要从入口"飞"进来 */
  private spawnParked(plate: string, color: string, code: string, bay: number): CarEntry {
    const e = this.spawnCar(plate, color, code,
      new THREE.Vector3(BAY_X[bay] ?? 0, 0, CAR_Z))
    e.phase = 'park'
    e.refs.group.rotation.y = 0
    e.pendingBay = null
    e.direct = true
    return e
  }

  /** 入口处选一个不与现有车辆重叠的生成位置 */
  private freeSpawnX(): number {
    let x = ENTRY_X
    for (let n = 0; n < 12; n++) {
      const clash = [...this.cars.values()].some(
        (e) => Math.abs(e.refs.group.position.x - x) < 6.4
          && Math.abs(e.refs.group.position.z - QUEUE_Z) < 3.5)
      if (!clash) break
      x += 6.4
    }
    return x
  }

  /** 撤掉排队占位车（真正的进站车要进来时，车道上只留一辆） */
  private clearPlaceholder() {
    const drop: string[] = []
    for (const [plate, e] of this.cars) {
      if (e.phase === 'queue' && !e.direct && e.pendingBay === null) drop.push(plate)
    }
    drop.forEach((p) => this.removeCar(p))
  }

  /**
   * 排队车道上还有没有车。只要有一辆在场（等位或正在切出），
   * 就不放下一个排队车进来——否则两辆会盯上同一个车位。
   */
  private queueLaneBusy(): boolean {
    for (const e of this.cars.values()) {
      if (e.phase === 'queue' && !e.direct && e.refs.group.position.z > LANE_Z + 1.2) {
        return true
      }
    }
    return false
  }

  /** 目标车位是否空着（没有刚停好还没走的车，也没有正在倒出来的车） */
  private bayFree(bay: number, except: string): boolean {
    const x = BAY_X[bay] ?? 0
    for (const [p, o] of this.cars) {
      if (p === except) continue
      const ox = o.refs.group.position.x
      if (o.phase === 'park' && Math.abs(ox - x) < 2.4) return false
      if (o.phase === 'exit' && o.refs.group.position.z < 12 && Math.abs(ox - x) < 3.2) return false
    }
    return true
  }

  /** 附近有没有别的车正在并线，避免两车在同一条弧线上叠住 */
  private laneClear(e: CarEntry): boolean {
    const x = e.refs.group.position.x
    for (const [p, o] of this.cars) {
      if (p === e.plate || o.phase !== 'merge') continue
      if (Math.abs(o.refs.group.position.x - x) < 7.5) return false
    }
    return true
  }

  /** 从排队位并入行车道，再开进车位（两端都是一条平滑曲线，不穿设施） */
  private startMerge(e: CarEntry, bay: number) {
    const x = BAY_X[bay] ?? 0
    const p0 = e.refs.group.position.clone()
    const pts: THREE.Vector3[] = [p0]

    // 先切到行车道：排队车道上还有别人，沿着它往西开会从车身上碾过去
    if (p0.z > LANE_Z + 1.2) {
      pts.push(new THREE.Vector3(Math.max(p0.x - 1.6, x + 3), 0, LANE_Z + 0.9))
    }
    if (p0.x - x > 8) pts.push(new THREE.Vector3(x + 6, 0, LANE_Z))
    pts.push(new THREE.Vector3(x + 1.6, 0, LANE_Z - 3.0))
    pts.push(new THREE.Vector3(x, 0, CAR_Z))

    const simSpeed = this.lastState?.clock.speed ?? 60
    // 比插枪时刻早不少到，留出"停稳—插枪"的余量
    this.setCourse(e, pts, 'merge', Math.max(0.3, (PLUG_DELAY_S * 0.6) / simSpeed))
    e.reverse = false
    e.pendingBay = null
  }

  /**
   * 离站：先在车位里倒车出来（车头始终朝向充电桩），
   * 再沿前场车道向西驶出——全程在前面，不会被车棚挡住。
   *
   * 用时和进站一样跟倍速走：60× 约 4 s，300× 约 0.8 s。
   * 出站车道同一时刻只有一辆车（tryStartExit 串行），所以按用时反算速度不会追尾。
   */
  private exitDuration(): number {
    const s = this.lastState?.clock.speed ?? 60
    return Math.max(0.5, Math.min(12, 200 / s))
  }

  private startExit(e: CarEntry) {
    const x = e.refs.group.position.x
    const total = this.exitDuration()
    e.reverse = true
    this.setCourse(e, [
      new THREE.Vector3(x, 0, CAR_Z),
      new THREE.Vector3(x, 0, 5.5),
      new THREE.Vector3(x, 0, EXIT_LANE_Z),
    ], 'exit', total * 0.3)
    e.profiled = true                  // 起步慢一点，别"弹射"
    e.nextPts = [
      new THREE.Vector3(x, 0, EXIT_LANE_Z),
      new THREE.Vector3(x - 4.0, 0, EXIT_LANE_Z),
      new THREE.Vector3(EXIT_X, 0, EXIT_LANE_Z),
      new THREE.Vector3(EXIT_X - 6, 0, EXIT_LANE_Z),
    ]
  }

  private setCourse(e: CarEntry, pts: THREE.Vector3[], phase: CarPhase, duration: number) {
    const curve = new THREE.CatmullRomCurve3(pts, false, 'centripetal', 0.5)
    e.curve = curve
    e.len = Math.max(1, curve.getLength())
    e.t = 0
    e.phase = phase
    e.profiled = false
    // 按"整段用时"反算速度，保证和后端的 PLUG_DELAY_S 对得上
    e.speed = e.len / Math.max(0.2, duration)
  }

  /** 起步慢—中间快—收尾慢，避免"瞬间起步/急停"的机器人感 */
  private static profile(t: number): number {
    return 0.35 + 0.65 * Math.sin(Math.PI * Math.min(1, Math.max(0.02, t))) ** 0.6
  }

  private removeCar(plate: string) {
    const e = this.cars.get(plate)
    if (!e) return
    this.carRoot.remove(e.refs.group)
    disposeTree(e.refs.group)
    this.cars.delete(plate)
  }

  private stepCars(dt: number) {
    const dead: string[] = []
    let launched = false

    for (const [plate, e] of this.cars) {
      const g = e.refs.group

      // 停好了但订单已经结束 → 倒车出位
      if (e.phase === 'park') {
        if (e.exitPending && this.tryStartExit(e)) e.exitPending = false
        continue
      }

      if (e.phase === 'queue') {
        const d = e.target.clone().sub(g.position)
        const dist = d.length()
        if (dist > 0.06) {
          const step = Math.min(dist, 8.0 * dt)
          g.position.addScaledVector(d.normalize(), step)
          e.refs.wheels.forEach((w) => (w.rotation.x -= step / 0.33))
        }
        g.rotation.y = Math.PI / 2
        // 先开到队头再起步；车位没空出来、或旁边有车正在并线，就继续等
        const arrived = e.direct || g.position.distanceTo(e.target) < 2.0
        if (e.pendingBay !== null && !launched && arrived
            && this.bayFree(e.pendingBay, plate) && this.laneClear(e)) {
          this.startMerge(e, e.pendingBay)
          launched = true
        }
        continue
      }

      if (!e.curve) continue
      const prof = e.profiled ? TwinScene.profile(e.t) : 1
      e.t = Math.min(1, e.t + (e.speed * prof * dt) / e.len)
      const p = e.curve.getPointAt(e.t)
      const p2 = e.curve.getPointAt(Math.min(1, e.t + 0.008))
      g.position.copy(p)
      const dir = p2.sub(p)
      const tgt = e.reverse
        ? 0
        : (dir.lengthSq() > 1e-6 ? Math.atan2(-dir.x, -dir.z) : g.rotation.y)
      g.rotation.y = lerpAngle(g.rotation.y, tgt, 1 - Math.exp(-10 * dt))
      const spin = (e.reverse ? -1 : 1) * (e.speed * dt) / 0.33
      e.refs.wheels.forEach((w) => (w.rotation.x -= spin))

      if (e.t >= 1) {
        if (e.phase === 'merge') {
          e.phase = 'park'
          e.curve = null
          g.rotation.y = 0
          // 有离站请求也不用急，下一帧在 park 分支里统一判断
        } else if (e.phase === 'exit') {
          if (e.nextPts) {
            const pts = e.nextPts
            e.nextPts = null
            e.reverse = false
            this.setCourse(e, pts, 'exit', this.exitDuration() * 0.7)
            e.profiled = true
          } else {
            dead.push(plate)
          }
        }
      }
    }
    dead.forEach((p) => this.removeCar(p))
  }

  /* ---------------------------------------------------------------- 环境 */
  private lastDt = 0.016

  private updateSky() {
    const s = this.lastState
    const hh = s ? hourOf(s.t_virtual) : 12
    const elev = Math.max(0, Math.sin((Math.PI * (hh - 6.3)) / 11.4))
    const day = smoothstep(0.01, 0.16, elev)

    const az = (Math.PI * (hh - 6)) / 12
    this.sun.position.set(Math.cos(az) * 55, 12 + elev * 62, Math.sin(az) * 40 + 12)
    this.sun.intensity = 0.3 + day * 2.9
    this.sun.color.setRGB(1, 0.96 + 0.03 * day, 0.9 + 0.08 * day)

    this.hemi.intensity = 0.3 + day * 1.0
    this.dayFactor = day
    // 立牌：白天只是白字，夜里整块字发光
    this.sign.glowMat.opacity = (1 - day) * 0.9

    const top = new THREE.Color('#050505').lerp(new THREE.Color('#c9cdc8'), day)
    const bottom = new THREE.Color('#0a0a0a').lerp(new THREE.Color('#e9ebe6'), day)
    this.sky.mat.uniforms.top.value.copy(top)
    this.sky.mat.uniforms.bottom.value.copy(bottom)
    ;(this.scene.fog as THREE.Fog).color.copy(bottom)
  }

  /* ---------------------------------------------------------------- 取景 */
  /** Agent 工具卡点设备 ID 时，把相机推到该设备并打一圈高亮。 */
  focusDevice(id: string) {
    const key = id.trim().toUpperCase()
    let target: THREE.Vector3
    let offset: THREE.Vector3

    const chargerIndex = CHARGER_X.findIndex(
      (_, i) => `DC-${String(i + 1).padStart(2, '0')}` === key,
    )
    if (chargerIndex >= 0) {
      target = new THREE.Vector3(BAY_X[chargerIndex] ?? 0, 0.9, CAR_Z)
      offset = new THREE.Vector3(7, 6.5, 16)
    } else if (key === 'BESS-01') {
      target = new THREE.Vector3(-19.5, 2.2, 4.2)
      offset = new THREE.Vector3(13, 8, 18)
    } else if (key === 'PV-01') {
      target = new THREE.Vector3(0, CANOPY_Y - 1.5, -8)
      offset = new THREE.Vector3(0, 9, 26)
    } else if (key === 'TR-01') {
      target = new THREE.Vector3(19.5, 2.2, 2.5)
      offset = new THREE.Vector3(-14, 8, 18)
    } else {
      return
    }

    this.userMoved = true
    this.focusTarget = target
    this.focusCamera = target.clone().add(offset)
    this.focusUntil = performance.now() + 5000

    if (!this.focusRing) {
      const mat = new THREE.MeshBasicMaterial({
        color: 0xd8b26a, transparent: true, opacity: 0.8,
        side: THREE.DoubleSide, depthWrite: false,
      })
      this.focusRing = new THREE.Mesh(new THREE.RingGeometry(2.2, 2.55, 48), mat)
      this.focusRing.rotation.x = -Math.PI / 2
      this.scene.add(this.focusRing)
    }
    this.focusRing.position.set(target.x, 0.06, target.z)
    this.focusRing.visible = true
  }

  /** 按视口比例自动取景，保证不管窗口多宽，站区都完整入画。 */
  private fitToStation() {
    if (this.userMoved) return
    const target = new THREE.Vector3(0, 4.0, 0)
    const dir = new THREE.Vector3(0.16, 0.34, 1).normalize()
    const halfW = 24.0
    const halfD = 14.0
    const tanV = Math.tan((this.camera.fov * Math.PI) / 360)
    const tanH = tanV * this.camera.aspect
    const dist = Math.max(halfD / tanV, halfW / tanH) * 1.12
    this.camera.position.copy(target).addScaledVector(dir, dist)
    this.controls.target.copy(target)
    this.controls.update()
  }

  /* ---------------------------------------------------------------- 循环 */
  private animate = () => {
    if (this.disposed) return
    this.raf = requestAnimationFrame(this.animate)
    const dt = Math.min(0.1, this.clock.getDelta())
    this.lastDt = dt

    if (this.target) this.lastState = this.target
    this.updateSky()
    this.stepCars(dt)

    // 充电桩轻微呼吸
    const t = performance.now() / 1000
    this.chargers.forEach((c, i) => {
      const active = this.lastState?.chargers[i]?.state === 'charging'
      c.group.position.y = active ? Math.sin(t * 2 + i) * 0.012 : 0
    })

    // Agent 设备聚焦：相机平滑靠近，地面高亮圈 5 秒后消失
    if (this.focusTarget && this.focusCamera) {
      this.controls.target.lerp(this.focusTarget, 0.14)
      this.camera.position.lerp(this.focusCamera, 0.14)
      if (this.camera.position.distanceTo(this.focusCamera) < 0.2) {
        this.focusTarget = null
        this.focusCamera = null
      }
    }
    if (this.focusRing) {
      const left = this.focusUntil - performance.now()
      this.focusRing.visible = left > 0
      if (left > 0) {
        const mat = this.focusRing.material as THREE.MeshBasicMaterial
        mat.opacity = 0.25 + 0.55 * Math.abs(Math.sin(performance.now() / 260))
      }
    }

    this.controls.update()
    this.composer.render()
    this.labelRenderer.render(this.scene, this.camera)
  }

  private resize() {
    const w = this.container.clientWidth
    const h = this.container.clientHeight
    if (!w || !h) return
    this.camera.aspect = w / h
    this.camera.updateProjectionMatrix()
    this.renderer.setSize(w, h)
    this.labelRenderer.setSize(w, h)
    this.composer.setSize(w, h)
    this.fitToStation()
  }

  dispose() {
    this.disposed = true
    cancelAnimationFrame(this.raf)
    this.ro?.disconnect()
    this.controls.dispose()
    disposeTree(this.scene)
    this.renderer.dispose()
    this.composer.dispose?.()
    this.renderer.domElement.remove()
    this.labelRenderer.domElement.remove()
  }
}

/* ------------------------------------------------------------------ 工具 */
function makeSkyDome() {
  const mat = new THREE.ShaderMaterial({
    uniforms: {
      top: { value: new THREE.Color('#2f6c9e') },
      bottom: { value: new THREE.Color('#17364d') },
    },
    vertexShader: `
      varying vec3 vDir;
      void main() {
        vDir = normalize(position);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }`,
    fragmentShader: `
      uniform vec3 top; uniform vec3 bottom; varying vec3 vDir;
      void main() {
        float h = clamp(vDir.y * 0.5 + 0.5, 0.0, 1.0);
        float t = smoothstep(0.44, 1.0, h);
        gl_FragColor = vec4(mix(bottom, top, t), 1.0);
      }`,
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    toneMapped: false,
  })
  const mesh = new THREE.Mesh(new THREE.SphereGeometry(240, 32, 20), mat)
  mesh.frustumCulled = false
  return { mesh, mat }
}

function quadBezier(a: THREE.Vector3, b: THREE.Vector3, c: THREE.Vector3, t: number) {
  const u = 1 - t
  return new THREE.Vector3(
    u * u * a.x + 2 * u * t * b.x + t * t * c.x,
    u * u * a.y + 2 * u * t * b.y + t * t * c.y,
    u * u * a.z + 2 * u * t * b.z + t * t * c.z,
  )
}
const easeOut = (t: number) => 1 - (1 - t) ** 3
const easeIn = (t: number) => t ** 3
function lerpAngle(a: number, b: number, t: number) {
  let d = ((b - a + Math.PI) % (Math.PI * 2)) - Math.PI
  if (d < -Math.PI) d += Math.PI * 2
  return a + d * t
}
const smoothstep = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)))
  return t * t * (3 - 2 * t)
}
function hourOf(iso: string) {
  const m = iso.match(/T(\d{2}):(\d{2})/)
  return m ? Number(m[1]) + Number(m[2]) / 60 : 12
}
export function disposeTree(root: THREE.Object3D) {
  root.traverse((o) => {
    const mesh = o as THREE.Mesh
    if (mesh.geometry) mesh.geometry.dispose()
    const mat = mesh.material as THREE.Material | THREE.Material[] | undefined
    if (Array.isArray(mat)) mat.forEach((m) => m.dispose())
    else mat?.dispose()
  })
}
