import { useEffect, useRef, useState } from 'react'
import { TwinScene } from '../three/TwinScene'
import { useTwin } from '../store'

export default function TwinView() {
  const host = useRef<HTMLDivElement>(null)
  const scene = useRef<TwinScene | null>(null)
  const [failed, setFailed] = useState(false)
  const mode = useTwin((s) => s.state?.mode ?? 'measured')

  useEffect(() => {
    if (!host.current) return

    // 降级：没有 WebGL（远程桌面、老显卡、被策略禁用）时不要整页崩掉，
    // 只把 3D 区域换成提示，左右面板和事件流继续实时刷新。
    let s: TwinScene
    try {
      s = new TwinScene(host.current)
    } catch (err) {
      console.error('[twin] 3D 初始化失败，降级为纯数据视图', err)
      setFailed(true)
      return
    }
    scene.current = s

    const st = useTwin.getState().state
    if (st) s.setState(st)

    const unsub = useTwin.subscribe((next) => {
      if (next.state) s.setState(next.state)
    })
    return () => {
      unsub()
      s.dispose()
      scene.current = null
    }
  }, [])

  useEffect(() => {
    const onFocus = (ev: Event) => {
      const id = (ev as CustomEvent<string>).detail
      if (id) scene.current?.focusDevice(id)
    }
    window.addEventListener('twin:focus', onFocus as EventListener)
    return () => window.removeEventListener('twin:focus', onFocus as EventListener)
  }, [])

  return (
    <section className="viewer">
      <div className="viewer-canvas" ref={host}>
        {failed && (
          <div className="viewer-fallback">
            <p className="fallback-title">三维视图不可用</p>
            <p className="fallback-hint">
              当前环境未启用 WebGL，站区模型已降级为纯数据视图；
              右侧事件流、KPI 与充电桩状态仍按实时数据刷新。
            </p>
          </div>
        )}
      </div>

      <div className="viewer-hud top-left">
        <span className="mode-badge">
          {mode === 'measured' ? '实测态' : mode === 'forecast' ? '推演态' : '回放态'}
        </span>
        <span className="hud-hint">拖拽旋转 · 滚轮缩放 · 右键平移</span>
      </div>

      <div className="viewer-hud bottom-right legend">
        <span><i style={{ background: 'var(--c-pv)' }} />光伏</span>
        <span><i style={{ background: 'var(--c-grid)' }} />电网</span>
        <span><i style={{ background: 'var(--c-bess)' }} />储能</span>
        <span><i style={{ background: 'var(--c-ev)' }} />充电</span>
      </div>
    </section>
  )
}
