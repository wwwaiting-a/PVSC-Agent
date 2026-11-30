/**
 * 场景构件工厂。全部用程序化几何 + Canvas 贴图，不依赖任何外部模型文件，
 * 便于打包和离线演示。
 */
import * as THREE from 'three'

// 充电桩做成"岛式"：立在两个车位之间，车头朝 -z 直接开进车位，桩在车的右前方
export const CHARGER_X = [-10, -5, 0, 5, 10, 15]
export const CHARGER_Z = 2.2
export const CAR_Z = 0.4
export const CANOPY_ROWS = [-15.5, -11, -6.5, -2, 2.5]
export const CANOPY_Y = 4.4
export const BESS_X = -19.5
export const TX_X = 19.5

/** 车道：+x 端入站 → 排队车道 → 行车道 → 车位 → 穿出后排 → -x 端出站 */
export const LANE_Z = 13.2
export const QUEUE_Z = 17.4
/** 出站车道：压在南侧，和并线车道（13.2）错开 3.4 m，避免两条流线交叉 */
export const EXIT_LANE_Z = 9.8
export const ENTRY_X = 34
export const EXIT_X = -34
export const EXIT_Z = -19.5

/* ------------------------------------------------------------------ 贴图 */

function canvasTexture(w: number, h: number, draw: (ctx: CanvasRenderingContext2D) => void) {
  const c = document.createElement('canvas')
  c.width = w
  c.height = h
  const ctx = c.getContext('2d')!
  draw(ctx)
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  tex.anisotropy = 8
  return tex
}

/** 整块场地：沥青 + 车位线 + 车道线，一次画进贴图，省几何体。 */
export function groundTexture(width: number, depth: number): THREE.Texture {
  const W = 2048
  const H = Math.round((W * depth) / width)
  const sx = W / width
  const sz = H / depth
  return canvasTexture(W, H, (ctx) => {
    ctx.fillStyle = '#3b4148'
    ctx.fillRect(0, 0, W, H)

    // 沥青颗粒
    for (let i = 0; i < 14000; i++) {
      const v = 58 + Math.random() * 34
      ctx.fillStyle = `rgba(${v},${v + 3},${v + 8},${0.05 + Math.random() * 0.14})`
      ctx.fillRect(Math.random() * W, Math.random() * H, 2, 2)
    }

    const toX = (x: number) => (x + width / 2) * sx
    const toZ = (z: number) => (z + depth / 2) * sz

    // 行车道（虚线）
    ctx.setLineDash([26, 22])
    ctx.strokeStyle = 'rgba(220,225,230,0.32)'
    ctx.lineWidth = 4
    ctx.beginPath()
    ctx.moveTo(toX(-30), toZ(LANE_Z))
    ctx.lineTo(toX(34), toZ(LANE_Z))
    ctx.stroke()
    ctx.setLineDash([])

    // 排队车道（黄实线）
    ctx.strokeStyle = 'rgba(230,200,80,0.45)'
    ctx.lineWidth = 4
    ctx.beginPath()
    ctx.moveTo(toX(-30), toZ(QUEUE_Z + 1.5))
    ctx.lineTo(toX(36), toZ(QUEUE_Z + 1.5))
    ctx.stroke()

    // 6 个充电车位
    for (let i = 0; i < 6; i++) {
      const x0 = -15 + i * 5
      ctx.strokeStyle = 'rgba(215,225,235,0.5)'
      ctx.lineWidth = 4
      ctx.beginPath()
      ctx.moveTo(toX(x0), toZ(-2.8))
      ctx.lineTo(toX(x0), toZ(4.8))
      ctx.stroke()

      // 车位号
      ctx.fillStyle = 'rgba(215,225,235,0.2)'
      ctx.font = `bold ${Math.round(2.1 * sz)}px ui-monospace, monospace`
      ctx.textAlign = 'center'
      ctx.fillText(`0${i + 1}`, toX(x0 + 2.5), toZ(3.7))
    }
    ctx.strokeStyle = 'rgba(215,225,235,0.5)'
    ctx.beginPath()
    ctx.moveTo(toX(15), toZ(-2.8))
    ctx.lineTo(toX(15), toZ(4.8))
    ctx.stroke()

    // 场地边界
    ctx.strokeStyle = 'rgba(120,140,160,0.35)'
    ctx.lineWidth = 3
    ctx.strokeRect(2, 2, W - 4, H - 4)
  })
}

/** 光伏组件表面：深蓝电池片 + 银色栅线 */
export function panelTexture(): THREE.Texture {
  return canvasTexture(256, 128, (ctx) => {
    ctx.fillStyle = '#24282d'
    ctx.fillRect(0, 0, 256, 128)
    ctx.strokeStyle = 'rgba(196,201,206,0.26)'
    ctx.lineWidth = 1
    for (let i = 1; i < 6; i++) {
      ctx.beginPath()
      ctx.moveTo(0, (i * 128) / 6)
      ctx.lineTo(256, (i * 128) / 6)
      ctx.stroke()
    }
    for (let i = 1; i < 10; i++) {
      ctx.beginPath()
      ctx.moveTo((i * 256) / 10, 0)
      ctx.lineTo((i * 256) / 10, 128)
      ctx.stroke()
    }
  })
}

/** 粒子用的柔光圆点 */
export function glowTexture(): THREE.Texture {
  return canvasTexture(64, 64, (ctx) => {
    const g = ctx.createRadialGradient(32, 32, 0, 32, 32, 32)
    g.addColorStop(0, 'rgba(255,255,255,1)')
    g.addColorStop(0.35, 'rgba(255,255,255,0.75)')
    g.addColorStop(1, 'rgba(255,255,255,0)')
    ctx.fillStyle = g
    ctx.fillRect(0, 0, 64, 64)
  })
}

/* ------------------------------------------------------------------ 地面 */

export function buildGround(width: number, depth: number): THREE.Mesh {
  const geo = new THREE.PlaneGeometry(width, depth)
  const mat = new THREE.MeshStandardMaterial({
    map: groundTexture(width, depth),
    roughness: 0.94,
    metalness: 0.02,
  })
  const mesh = new THREE.Mesh(geo, mat)
  mesh.rotation.x = -Math.PI / 2
  mesh.receiveShadow = true
  mesh.name = 'ground'
  return mesh
}

/* ------------------------------------------------------------------ 光伏车棚 */

export interface CanopyRefs {
  group: THREE.Group
  panelMat: THREE.MeshStandardMaterial
}

export function buildCanopy(): CanopyRefs {
  const group = new THREE.Group()
  const panelMat = new THREE.MeshStandardMaterial({
    map: panelTexture(),
    color: 0xffffff,
    roughness: 0.34,
    metalness: 0.5,
    emissive: new THREE.Color('#d9d9d2'),
    emissiveIntensity: 0.02,
  })
  const frameMat = new THREE.MeshStandardMaterial({ color: 0x2b3239, roughness: 0.55, metalness: 0.8 })
  const moduleGeo = new THREE.BoxGeometry(2.9, 0.07, 3.5)
  const N = 12
  const PITCH = 3.05

  for (const z of CANOPY_ROWS) {
    for (let i = 0; i < N; i++) {
      const x = -(N - 1) / 2 * PITCH + i * PITCH
      const m = new THREE.Mesh(moduleGeo, panelMat)
      m.position.set(x, CANOPY_Y, z)
      m.rotation.x = -0.10
      m.castShadow = false
      m.receiveShadow = false
      group.add(m)
    }
    // 横梁
    const beam = new THREE.Mesh(new THREE.BoxGeometry(37.6, 0.16, 0.16), frameMat)
    beam.position.set(0, CANOPY_Y - 0.12, z + 1.75)
    group.add(beam)
    const beam2 = beam.clone()
    beam2.position.z = z - 1.75
    group.add(beam2)

    // 立柱
    for (const px of [-18, 0, 18]) {
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.13, CANOPY_Y, 10), frameMat)
      post.position.set(px, CANOPY_Y / 2, z + 1.7)
      post.castShadow = true
      group.add(post)
    }
  }
  group.name = 'canopy'
  return { group, panelMat }
}

/* ------------------------------------------------------------------ 储能 */

export function buildBess(): { group: THREE.Group; socBar: THREE.Mesh; socMat: THREE.MeshBasicMaterial } {
  const group = new THREE.Group()
  const shell = new THREE.MeshStandardMaterial({ color: 0xaab5c0, roughness: 0.42, metalness: 0.45 })
  const dark = new THREE.MeshStandardMaterial({ color: 0x161c23, roughness: 0.7, metalness: 0.4 })
  const accent = new THREE.MeshStandardMaterial({ color: 0x2a6f9e, roughness: 0.4, metalness: 0.3 })

  for (let i = 0; i < 2; i++) {
    const box = new THREE.Mesh(new THREE.BoxGeometry(5.2, 2.5, 2.2), shell)
    box.position.set(BESS_X, 1.25, 1.4 + i * 3.6)
    box.castShadow = true
    box.receiveShadow = true
    group.add(box)

    // 底座
    const plinth = new THREE.Mesh(new THREE.BoxGeometry(5.4, 0.22, 2.4), dark)
    plinth.position.set(BESS_X, 0.11, 1.4 + i * 3.6)
    group.add(plinth)

    // 顶部空调
    const hvac = new THREE.Mesh(new THREE.BoxGeometry(2.6, 0.42, 1.8), dark)
    hvac.position.set(BESS_X - 0.6, 2.71, 1.4 + i * 3.6)
    group.add(hvac)

    // 蓝色装饰条
    const stripe = new THREE.Mesh(new THREE.BoxGeometry(5.24, 0.16, 2.24), accent)
    stripe.position.set(BESS_X, 2.1, 1.4 + i * 3.6)
    group.add(stripe)

    // 散热风扇
    for (let k = 0; k < 3; k++) {
      const fan = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.28, 0.1, 14), dark)
      fan.rotation.z = Math.PI / 2
      fan.position.set(BESS_X + 2.65, 1.5, 0.7 + i * 3.6 + k * 0.62)
      group.add(fan)
    }
    // 门缝
    const door = new THREE.Mesh(new THREE.BoxGeometry(0.06, 2.1, 2.0), dark)
    door.position.set(BESS_X + 2.68, 1.2, 1.4 + i * 3.6)
    group.add(door)
  }

  // SOC 灯带（贴在第二台集装箱右前方）
  const socMat = new THREE.MeshBasicMaterial({ color: '#7fae94', transparent: true, opacity: 0.9 })
  const socBar = new THREE.Mesh(new THREE.BoxGeometry(0.08, 1.6, 0.24), socMat)
  socBar.position.set(BESS_X + 2.72, 1.35, 5.0)
  group.add(socBar)

  group.name = 'bess'
  return { group, socBar, socMat }
}

/* ------------------------------------------------------------------ 箱变 */

export function buildTransformer(): THREE.Group {
  const group = new THREE.Group()
  const shell = new THREE.MeshStandardMaterial({ color: 0x6b7683, roughness: 0.62, metalness: 0.6 })
  const base = new THREE.Mesh(new THREE.BoxGeometry(4.2, 0.35, 3.0), shell)
  base.position.y = 0.18
  group.add(base)

  const body = new THREE.Mesh(new THREE.BoxGeometry(3.6, 2.4, 2.4), shell)
  body.position.y = 1.55
  body.castShadow = true
  group.add(body)

  // 散热片
  for (let i = 0; i < 7; i++) {
    const fin = new THREE.Mesh(new THREE.BoxGeometry(0.08, 2.0, 0.5), shell)
    fin.position.set(-1.5 + i * 0.5, 1.55, 1.35)
    group.add(fin)
  }
  // 套管
  for (let i = 0; i < 3; i++) {
    const bush = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.16, 0.75, 10), shell)
    bush.position.set(-0.9 + i * 0.9, 3.05, 0)
    group.add(bush)
  }
  group.position.set(TX_X, 0, 2.5)
  group.name = 'transformer'
  return group
}

/* ------------------------------------------------------------------ 充电桩 */

export interface ChargerRefs {
  group: THREE.Group
  screenMat: THREE.MeshBasicMaterial
  ringMat: THREE.MeshBasicMaterial
  lightMat: THREE.MeshBasicMaterial
}

export function buildCharger(x: number, z: number): ChargerRefs {
  const group = new THREE.Group()
  const bodyMat = new THREE.MeshStandardMaterial({ color: 0xe9edf1, roughness: 0.45, metalness: 0.25 })
  const trimMat = new THREE.MeshStandardMaterial({ color: 0x2c343c, roughness: 0.5, metalness: 0.6 })

  const body = new THREE.Mesh(new THREE.BoxGeometry(0.62, 1.7, 0.44), bodyMat)
  body.position.y = 0.9
  body.castShadow = true
  group.add(body)

  const foot = new THREE.Mesh(new THREE.BoxGeometry(0.8, 0.12, 0.6), trimMat)
  foot.position.y = 0.06
  group.add(foot)

  const head = new THREE.Mesh(new THREE.BoxGeometry(0.66, 0.34, 0.46), trimMat)
  head.position.y = 1.82
  group.add(head)

  const screenMat = new THREE.MeshBasicMaterial({ color: '#6d6d68' })
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(0.44, 0.28), screenMat)
  screen.position.set(0, 1.45, 0.226)
  group.add(screen)

  // 状态灯环
  const ringMat = new THREE.MeshBasicMaterial({ color: '#9a9a94', transparent: true, opacity: 0.8 })
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.16, 0.025, 8, 26), ringMat)
  ring.rotation.x = -Math.PI / 2
  ring.position.set(0, 2.02, 0)
  group.add(ring)

  // 充电枪
  const gun = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.3, 0.16), trimMat)
  gun.position.set(0.0, 1.05, 0.3)
  group.add(gun)

  const lightMat = new THREE.MeshBasicMaterial({ color: '#38e1ff', transparent: true, opacity: 0.0 })
  const halo = new THREE.Mesh(new THREE.CircleGeometry(0.85, 24), lightMat)
  halo.rotation.x = -Math.PI / 2
  halo.position.y = 0.02
  group.add(halo)

  group.position.set(x, 0, z)
  group.name = 'charger'
  return { group, screenMat, ringMat, lightMat }
}

/* ------------------------------------------------------------------ 车辆 */

export interface CarRefs {
  group: THREE.Group
  wheels: THREE.Object3D[]
  length: number
}

export type CarKind = 'hatch' | 'sedan' | 'mpv'

interface CarDims {
  L: number
  W: number
  H: number
  kind: CarKind
}

/** 各车型真实外形尺寸（米）。车长直接决定它在车位里占多少。 */
const CAR_DIMS: Record<string, CarDims> = {
  'MINI-EV': { L: 3.25, W: 1.62, H: 1.60, kind: 'hatch' },
  'BYD-DOLPHIN': { L: 4.29, W: 1.77, H: 1.57, kind: 'hatch' },
  'TESLA-M3': { L: 4.72, W: 1.85, H: 1.44, kind: 'sedan' },
  'BYD-HAN': { L: 4.99, W: 1.91, H: 1.50, kind: 'sedan' },
  'NIO-ET5': { L: 4.79, W: 1.96, H: 1.50, kind: 'sedan' },
  'LI-MEGA': { L: 5.35, W: 1.96, H: 1.85, kind: 'mpv' },
}

/** 车身侧面轮廓：x 为车长比例（+0.5 是车头），y 为车高比例 */
const BODY_PROFILE: Record<CarKind, [number, number][]> = {
  sedan: [
    [-0.50, 0.26], [-0.50, 0.46], [-0.455, 0.60], [-0.28, 0.645], [-0.05, 0.655],
    [0.26, 0.635], [0.38, 0.545], [0.47, 0.49], [0.50, 0.40], [0.50, 0.26],
  ],
  hatch: [
    [-0.50, 0.24], [-0.50, 0.55], [-0.455, 0.685], [-0.20, 0.705], [0.06, 0.705],
    [0.28, 0.66], [0.41, 0.52], [0.49, 0.44], [0.50, 0.36], [0.50, 0.24],
  ],
  mpv: [
    [-0.50, 0.22], [-0.50, 0.58], [-0.465, 0.725], [-0.28, 0.755], [0.02, 0.76],
    [0.24, 0.735], [0.36, 0.60], [0.45, 0.50], [0.50, 0.40], [0.50, 0.22],
  ],
}

/** 座舱轮廓四点：前风挡下沿 → 车顶前 → 车顶后 → 后风挡下沿 */
const CABIN_PROFILE: Record<CarKind, [number, number][]> = {
  sedan: [[0.24, 0.63], [0.10, 0.99], [-0.26, 1.0], [-0.38, 0.64]],
  hatch: [[0.22, 0.70], [0.08, 0.995], [-0.36, 1.0], [-0.44, 0.72]],
  mpv: [[0.30, 0.75], [0.18, 0.99], [-0.42, 1.0], [-0.48, 0.78]],
}

function profileShape(pts: [number, number][], L: number, H: number): THREE.Shape {
  const s = new THREE.Shape()
  s.moveTo(pts[0][0] * L, pts[0][1] * H)
  for (let i = 1; i < pts.length; i++) s.lineTo(pts[i][0] * L, pts[i][1] * H)
  s.closePath()
  return s
}

/** 把侧面轮廓沿车宽方向挤出，再把"车头"转到 -z */
function extrudeAcross(shape: THREE.Shape, width: number, bevel = 0.03): THREE.BufferGeometry {
  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: width,
    bevelEnabled: true,
    bevelSize: bevel,
    bevelThickness: bevel,
    bevelSegments: 2,
    steps: 1,
    curveSegments: 6,
  })
  geo.translate(0, 0, -width / 2)
  geo.rotateY(Math.PI / 2)
  geo.computeVertexNormals()
  return geo
}

/**
 * 程序化车辆：侧面轮廓挤出 + 独立座舱 + 轮毂。
 * 车身沿 -z 朝前（与车位朝向一致），原点在车底中心。
 */
export function buildCar(color: string, modelCode = 'TESLA-M3'): CarRefs {
  const dims = CAR_DIMS[modelCode] ?? CAR_DIMS['TESLA-M3']
  const { L, W, H, kind } = dims
  const group = new THREE.Group()

  const bodyMat = new THREE.MeshStandardMaterial({ color, roughness: 0.26, metalness: 0.55 })
  const glassMat = new THREE.MeshStandardMaterial({
    color: 0x1e2f3d, roughness: 0.08, metalness: 0.7,
    emissive: new THREE.Color('#16242f'), emissiveIntensity: 0.55,
  })
  const tyreMat = new THREE.MeshStandardMaterial({ color: 0x121518, roughness: 0.95 })
  const rimMat = new THREE.MeshStandardMaterial({ color: 0xb9c3cd, roughness: 0.25, metalness: 0.95 })
  const trimMat = new THREE.MeshStandardMaterial({ color: 0x1a1f24, roughness: 0.6, metalness: 0.4 })

  // 车身
  const body = new THREE.Mesh(extrudeAcross(profileShape(BODY_PROFILE[kind], L, H), W, 0.05), bodyMat)
  body.castShadow = true
  body.receiveShadow = true
  group.add(body)

  // 下裙边：压深一点，车才"站得住"（不能盖住轮子）
  const skirt = new THREE.Mesh(new THREE.BoxGeometry(W * 0.84, 0.10 * H, L * 0.80), trimMat)
  skirt.position.y = 0.16 * H
  group.add(skirt)

  // 落地阴影贴片：没有它，车看起来像浮在地上
  const shadow = new THREE.Mesh(
    new THREE.PlaneGeometry(W * 1.45, L * 1.06),
    new THREE.MeshBasicMaterial({
      map: glowTexture(), color: 0x000000, transparent: true, opacity: 0.55,
      depthWrite: false, blending: THREE.NormalBlending,
    }),
  )
  shadow.rotation.x = -Math.PI / 2
  shadow.position.y = 0.015
  group.add(shadow)

  // 座舱玻璃
  const cabin = new THREE.Mesh(
    extrudeAcross(profileShape(CABIN_PROFILE[kind], L, H), W * 0.9, 0.02),
    glassMat,
  )
  cabin.castShadow = true
  group.add(cabin)

  // 车顶盖
  const cab = CABIN_PROFILE[kind]
  const zFront = -cab[1][0] * L
  const zRear = -cab[2][0] * L
  const roof = new THREE.Mesh(
    new THREE.BoxGeometry(W * 0.88, 0.07, Math.abs(zFront - zRear) - 0.06), bodyMat)
  roof.position.set(0, H + 0.02, (zFront + zRear) / 2)
  group.add(roof)

  // 前后灯
  const headMat = new THREE.MeshBasicMaterial({ color: '#e8f6ff' })
  const tailMat = new THREE.MeshBasicMaterial({ color: '#ff3b3b' })
  for (const sx of [-1, 1]) {
    const h = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.08, 0.06), headMat)
    h.position.set(sx * (W / 2 - 0.30), H * 0.56, -L / 2 + 0.02)
    group.add(h)
    const t = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.07, 0.05), tailMat)
    t.position.set(sx * (W / 2 - 0.28), H * 0.60, L / 2 - 0.02)
    group.add(t)
    // 后视镜
    const m = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.07, 0.1), trimMat)
    m.position.set(sx * (W / 2 + 0.06), H * 0.73, -L * 0.08)
    group.add(m)
  }

  // 车轮：用 pivot 包一层，转动时绕车轴而非模型自身轴
  const r = kind === 'mpv' ? 0.37 : kind === 'hatch' ? 0.32 : 0.34
  const wheelGeo = new THREE.CylinderGeometry(r, r, 0.22, 16)
  const rimGeo = new THREE.CylinderGeometry(r * 0.56, r * 0.56, 0.24, 10)
  const wheels: THREE.Object3D[] = []
  for (const sx of [-1, 1]) {
    for (const sz of [-1, 1]) {
      const pivot = new THREE.Group()
      pivot.position.set(sx * (W / 2 - 0.02), r, sz * L * 0.31)
      const tyre = new THREE.Mesh(wheelGeo, tyreMat)
      tyre.rotation.z = Math.PI / 2
      tyre.castShadow = true
      pivot.add(tyre)
      const rim = new THREE.Mesh(rimGeo, rimMat)
      rim.rotation.z = Math.PI / 2
      pivot.add(rim)
      group.add(pivot)
      wheels.push(pivot)
    }
  }

  group.name = 'car'
  return { group, wheels, length: L }
}

/* ------------------------------------------------------------------ 附属建筑 */

/** 值班室：简单体块 + 玻璃带 + 屋顶设备，负责填住画面右下方的空白。 */
export function buildOffice(): THREE.Group {
  const g = new THREE.Group()
  const wall = new THREE.MeshStandardMaterial({ color: 0xdfe4ea, roughness: 0.72, metalness: 0.08 })
  const trim = new THREE.MeshStandardMaterial({ color: 0x39424c, roughness: 0.6, metalness: 0.4 })
  const glass = new THREE.MeshStandardMaterial({
    color: 0x2b4a63, roughness: 0.15, metalness: 0.85, emissive: new THREE.Color('#0d2233'),
    emissiveIntensity: 0.6,
  })

  const body = new THREE.Mesh(new THREE.BoxGeometry(9, 3.2, 5.4), wall)
  body.position.y = 1.7
  body.castShadow = true
  body.receiveShadow = true
  g.add(body)

  const roof = new THREE.Mesh(new THREE.BoxGeometry(9.6, 0.25, 6.0), trim)
  roof.position.y = 3.42
  g.add(roof)

  // 玻璃带
  const strip = new THREE.Mesh(new THREE.BoxGeometry(9.02, 1.1, 4.4), glass)
  strip.position.y = 2.1
  g.add(strip)
  for (let i = -4; i <= 4; i += 1) {
    const mullion = new THREE.Mesh(new THREE.BoxGeometry(0.12, 1.16, 5.44), trim)
    mullion.position.set(i, 2.1, 0)
    g.add(mullion)
  }

  // 门
  const door = new THREE.Mesh(new THREE.BoxGeometry(1.3, 2.2, 0.12), trim)
  door.position.set(-2.6, 1.15, 2.72)
  g.add(door)

  // 屋顶空调
  const ac = new THREE.Mesh(new THREE.BoxGeometry(1.8, 0.7, 1.2), trim)
  ac.position.set(2.4, 3.9, 0.6)
  g.add(ac)

  g.name = 'office'
  return g
}

/** 简单的行道树，纯几何体，成本低但能显著改善场地观感。 */
export function buildTree(scale = 1): THREE.Group {
  const g = new THREE.Group()
  const trunkMat = new THREE.MeshStandardMaterial({ color: 0x6d5945, roughness: 0.95 })
  const leafMat = new THREE.MeshStandardMaterial({ color: 0x3d8455, roughness: 0.9 })

  const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.13, 0.2, 2.4, 8), trunkMat)
  trunk.position.y = 1.2
  trunk.castShadow = true
  g.add(trunk)

  const blobs: [number, number, number, number][] = [
    [0, 3.0, 0, 1.05],
    [0.55, 2.6, 0.3, 0.72],
    [-0.5, 2.7, -0.25, 0.66],
  ]
  for (const [x, y, z, r] of blobs) {
    const leaf = new THREE.Mesh(new THREE.IcosahedronGeometry(r, 1), leafMat)
    leaf.position.set(x, y, z)
    leaf.castShadow = true
    g.add(leaf)
  }
  g.scale.setScalar(scale)
  return g
}

/* ------------------------------------------------------------------ 能量流 */

export interface FlowRefs {
  curve: THREE.CatmullRomCurve3
  points: THREE.Points
  mat: THREE.PointsMaterial
  phase: number
}

export function buildFlow(points: [number, number, number][], color: string, count = 22): FlowRefs {
  const curve = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)))
  const geo = new THREE.BufferGeometry()
  const pos = new Float32Array(count * 3)
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  const mat = new THREE.PointsMaterial({
    color: new THREE.Color(color),
    size: 0.34,
    map: glowTexture(),
    transparent: true,
    opacity: 0.95,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    sizeAttenuation: true,
  })
  const pts = new THREE.Points(geo, mat)
  pts.frustumCulled = false
  return { curve, points: pts, mat, phase: 0 }
}

export function updateFlow(flow: FlowRefs, speed: number, dt: number) {
  flow.phase = (flow.phase + speed * dt * 0.16) % 1
  const attr = flow.points.geometry.getAttribute('position') as THREE.BufferAttribute
  const n = attr.count
  const v = new THREE.Vector3()
  for (let i = 0; i < n; i++) {
    let u = (i / n + flow.phase) % 1
    if (u < 0) u += 1
    flow.curve.getPointAt(u, v)
    attr.setXYZ(i, v.x, v.y, v.z)
  }
  attr.needsUpdate = true
}

/* ------------------------------------------------------------------ 立牌 */

export interface SignRefs {
  group: THREE.Group
  textMat: THREE.MeshBasicMaterial
  glowMat: THREE.MeshBasicMaterial
}

/** 把文字画进 canvas；glow=true 时用阴影模糊堆出一圈光晕 */
function makeTextTexture(text: string, glow: boolean): THREE.Texture {
  const W = 1024
  const H = 384
  const c = document.createElement('canvas')
  c.width = W
  c.height = H
  const ctx = c.getContext('2d')!
  ctx.clearRect(0, 0, W, H)
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'

  // 字号自动收缩到画布宽度的 86%
  let size = 190
  const font = (px: number) => `bold ${px}px "Microsoft YaHei", "PingFang SC", "Noto Sans SC", sans-serif`
  ctx.font = font(size)
  while (ctx.measureText(text).width > W * 0.86 && size > 40) {
    size -= 4
    ctx.font = font(size)
  }

  if (glow) {
    ctx.shadowColor = '#ffffff'
    ctx.shadowBlur = 54
    ctx.fillStyle = 'rgba(255,255,255,0.95)'
    for (let i = 0; i < 3; i++) ctx.fillText(text, W / 2, H / 2)
    ctx.shadowBlur = 0
    ctx.fillStyle = 'rgba(255,255,255,0.30)'
    ctx.fillText(text, W / 2, H / 2)
  } else {
    ctx.fillStyle = '#ffffff'
    ctx.fillText(text, W / 2, H / 2)
  }

  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  tex.anisotropy = 8
  return tex
}

/** 站前立牌：深色面板 + 白色字，夜里字会发光（glowMat 的透明度由昼夜因子驱动） */
export function buildSign(text: string): SignRefs {
  const group = new THREE.Group()
  const frameMat = new THREE.MeshStandardMaterial({ color: 0x2b2e33, roughness: 0.5, metalness: 0.75 })
  const panelMat = new THREE.MeshStandardMaterial({ color: 0x0e1013, roughness: 0.45, metalness: 0.35 })

  const base = new THREE.Mesh(new THREE.BoxGeometry(4.0, 0.22, 0.95), frameMat)
  base.position.y = 0.11
  base.castShadow = true
  group.add(base)

  for (const sx of [-1.45, 1.45]) {
    const post = new THREE.Mesh(new THREE.BoxGeometry(0.18, 3.1, 0.18), frameMat)
    post.position.set(sx, 1.55, 0)
    post.castShadow = true
    group.add(post)
  }

  const border = new THREE.Mesh(new THREE.BoxGeometry(3.72, 1.55, 0.1), frameMat)
  border.position.set(0, 3.05, -0.03)
  group.add(border)

  const panel = new THREE.Mesh(new THREE.BoxGeometry(3.56, 1.39, 0.16), panelMat)
  panel.position.set(0, 3.05, 0)
  panel.castShadow = true
  group.add(panel)

  const textMat = new THREE.MeshBasicMaterial({
    map: makeTextTexture(text, false), transparent: true,
    depthWrite: false, toneMapped: false,
  })
  const textMesh = new THREE.Mesh(new THREE.PlaneGeometry(3.2, 1.2), textMat)
  textMesh.position.set(0, 3.05, 0.086)
  group.add(textMesh)

  const glowMat = new THREE.MeshBasicMaterial({
    map: makeTextTexture(text, true), transparent: true, opacity: 0,
    blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false,
  })
  const glowMesh = new THREE.Mesh(new THREE.PlaneGeometry(3.65, 1.7), glowMat)
  glowMesh.position.set(0, 3.05, 0.074)
  group.add(glowMesh)

  group.name = 'sign'
  return { group, textMat, glowMat }
}
