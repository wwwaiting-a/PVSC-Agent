import * as THREE from 'three'
import { buildCar } from '../frontend/src/three/props'

const VEHICLES: Record<string, { color: string; body: string }> = {
  'MINI-EV': { color: '#9ec5f0', body: '微型两厢' },
  'BYD-DOLPHIN': { color: '#7fd1c1', body: '小型两厢' },
  'TESLA-M3': { color: '#e8e8e8', body: '中型轿车' },
  'BYD-HAN': { color: '#c0392b', body: '中大型轿车' },
  'NIO-ET5': { color: '#5b8def', body: '中型轿车' },
  'LI-MEGA': { color: '#8d8d8d', body: '大型 MPV' },
}

const code = new URLSearchParams(location.search).get('code') || 'TESLA-M3'
const v = VEHICLES[code] || VEHICLES['TESLA-M3']

const scene = new THREE.Scene()
scene.fog = new THREE.FogExp2(0x070a0f, 0.026)

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
renderer.setSize(innerWidth, innerHeight)
renderer.shadowMap.enabled = true
renderer.shadowMap.type = THREE.PCFSoftShadowMap
renderer.outputColorSpace = THREE.SRGBColorSpace
renderer.toneMapping = THREE.ACESFilmicToneMapping
renderer.toneMappingExposure = 1.12
document.body.appendChild(renderer.domElement)

const car = buildCar(v.color, code)
scene.add(car.group)

// 实际模型的车头朝 -z；相机放在 +x / -z，得到侧前视角
const L = car.length
const H = 1.7
const camera = new THREE.PerspectiveCamera(31, innerWidth / innerHeight, 0.1, 100)
const dist = Math.max(7.2, L * 1.95)
camera.position.set(dist, H * 1.25 + 0.35, -L * 0.55)
camera.lookAt(0, H * 0.40, 0)

// ------------------------------------------------------------------ lights
scene.add(new THREE.HemisphereLight(0xc7dcff, 0x070a0d, 0.78))

const key = new THREE.DirectionalLight(0xffffff, 3.0)
key.position.set(-5, 8, 5)
key.castShadow = true
key.shadow.mapSize.set(2048, 2048)
key.shadow.camera.near = 0.5
key.shadow.camera.far = 28
key.shadow.camera.left = -8
key.shadow.camera.right = 8
key.shadow.camera.top = 8
key.shadow.camera.bottom = -8
key.shadow.bias = -0.0006
scene.add(key)

const fill = new THREE.DirectionalLight(0xffffff, 1.55)
fill.position.set(4, 4.5, 6)
scene.add(fill)

const rim = new THREE.DirectionalLight(0x78b6ff, 1.15)
rim.position.set(6, 4, -6)
scene.add(rim)

const warm = new THREE.PointLight(0xffb27a, 10, 10, 2)
warm.position.set(-3.5, 2.2, 4)
scene.add(warm)

// ------------------------------------------------------------------ studio floor
const radius = Math.max(3.0, L * 0.72)
const platform = new THREE.Mesh(
  new THREE.CircleGeometry(radius, 64),
  new THREE.MeshStandardMaterial({ color: 0x0b1118, roughness: 0.78, metalness: 0.18 }),
)
platform.rotation.x = -Math.PI / 2
platform.position.y = 0.006
platform.receiveShadow = true
scene.add(platform)

const ring = new THREE.Mesh(
  new THREE.RingGeometry(radius * 0.985, radius, 64),
  new THREE.MeshBasicMaterial({ color: 0x335f86, transparent: true, opacity: 0.78,
                               side: THREE.DoubleSide }),
)
ring.rotation.x = -Math.PI / 2
ring.position.y = 0.012
scene.add(ring)

const grid = new THREE.GridHelper(30, 30, 0x1b2836, 0x101820)
grid.position.y = 0.004
;(grid.material as THREE.Material).transparent = true
;(grid.material as THREE.Material).opacity = 0.30
scene.add(grid)

// 车底柔光
const glow = new THREE.Mesh(
  new THREE.CircleGeometry(radius * 0.80, 48),
  new THREE.MeshBasicMaterial({ color: 0x1c4c78, transparent: true, opacity: 0.10 }),
)
glow.rotation.x = -Math.PI / 2
glow.position.y = 0.007
scene.add(glow)

addEventListener('resize', () => {
  camera.aspect = innerWidth / innerHeight
  camera.updateProjectionMatrix()
  renderer.setSize(innerWidth, innerHeight)
})

let frames = 0
function loop() {
  renderer.render(scene, camera)
  frames += 1
  if (frames > 2) (window as any).__ready = true
  requestAnimationFrame(loop)
}
loop()
