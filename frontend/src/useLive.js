import { useEffect, useRef, useState } from 'react'
import { api, BASE } from './api'

const merge = (list, items, key) =>
  [...new Map([...list, ...items].map(x => [x[key], x])).values()].sort((a, b) => a[key] - b[key])

export function useLive(matchId) {
  const [balls, setBalls] = useState([])
  const [chat, setChat] = useState([])
  const [online, setOnline] = useState(false)
  const last = useRef(0)

  useEffect(() => {
    let socket, timer, stopped = false, delay = 500
    const connect = () => {
      const since = last.current || -30
      socket = new WebSocket(`${BASE.replace(/^http/, 'ws')}/ws?matchId=${matchId}&since=${since}`)
      socket.onopen = () => {
        setOnline(true)
        delay = 500
        api(`/matches/${matchId}/chat`).then(d => setChat(c => merge(c, d.messages, 'id').slice(-100))).catch(() => {})
      }
      socket.onmessage = e => {
        const m = JSON.parse(e.data)
        if (m.type === 'ball') {
          last.current = m.seq
          setBalls(b => merge(b, [m], 'seq').slice(-150))
        } else if (m.type === 'commentary') {
          setBalls(b => b.map(x => x.seq === m.seq ? { ...x, commentary: m.text } : x))
        } else if (m.type === 'chat') setChat(c => merge(c, [m], 'id').slice(-100))
      }
      socket.onclose = () => {
        if (stopped) return
        setOnline(false)
        timer = setTimeout(connect, delay)
        delay = Math.min(delay * 2, 8000)
      }
    }
    connect()
    return () => { stopped = true; clearTimeout(timer); socket.close() }
  }, [matchId])

  return { balls, chat, online }
}
