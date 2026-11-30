import { useEffect } from 'react'
import { startStream, useTwin } from './store'
import TopBar from './components/TopBar'
import KpiRail from './components/KpiRail'
import TwinView from './components/TwinView'
import SideRail from './components/SideRail'
import ChargerBar from './components/ChargerBar'
import AgentConsole from './components/AgentConsole'
import HistoryPanel from './components/HistoryPanel'

/** 06:30–17:30 用白底，其余时间黑底（和场景里的日出日落对齐） */
const DAY_START = 6.5
const DAY_END = 17.5

export default function App() {
  const tVirtual = useTwin((s) => s.state?.t_virtual)

  useEffect(() => {
    startStream()
  }, [])

  useEffect(() => {
    const h = tVirtual
      ? Number(tVirtual.slice(11, 13)) + Number(tVirtual.slice(14, 16)) / 60
      : 12
    const day = h >= DAY_START && h < DAY_END
    document.documentElement.dataset.theme = day ? 'light' : 'dark'
  }, [tVirtual])

  return (
    <div className="app">
      <TopBar />
      <main className="stage">
        <KpiRail />
        <TwinView />
        <SideRail />
      </main>
      <ChargerBar />
      <AgentConsole />
      <HistoryPanel />
    </div>
  )
}
