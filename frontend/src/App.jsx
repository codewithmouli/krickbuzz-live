import { useEffect, useState } from 'react'
import { api } from './api'
import { useLive } from './useLive'

const label = b => b.wicket ? 'W' : b.extra ? b.extra : String(b.bat_runs)
const Disc = ({ b }) => <span className={`disc ${b.wicket ? 'out' : b.bat_runs >= 4 ? 'boundary' : ''}`}>{label(b)}</span>

function Auth({ onDone }) {
  const [signup, setSignup] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(e) {
    e.preventDefault()
    setBusy(true); setError('')
    try {
      onDone(await api(`/auth/${signup ? 'signup' : 'login'}`, Object.fromEntries(new FormData(e.target))))
    } catch (err) { setError(err.message) }
    setBusy(false)
  }
  return (
    <form className="stack" onSubmit={submit}>
      <h2>{signup ? 'Create your account' : 'Log in to join the match'}</h2>
      {signup && <label>Name<input name="name" required maxLength={40} /></label>}
      <label>Email<input name="email" type="email" required /></label>
      <label>Password<input name="password" type="password" required minLength={6} /></label>
      <button disabled={busy}>{busy ? 'Please wait…' : signup ? 'Sign up' : 'Log in'}</button>
      {error && <p role="alert" className="error">{error}</p>}
      <button type="button" className="link" onClick={() => setSignup(!signup)}>
        {signup ? 'I already have an account' : 'Create an account'}
      </button>
    </form>
  )
}

function useSend(onExpired) {
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  async function run(task) {
    setBusy(true); setNote('')
    try { await task() } catch (e) { e.status === 401 ? onExpired() : setNote(e.message) }
    setBusy(false)
  }
  return { note, setNote, busy, run }
}

function Predict({ ball, token, onExpired }) {
  const { note, setNote, busy, run } = useSend(onExpired)
  const [rows, setRows] = useState(null)
  const next = ball && { innings: ball.state.innings, over: ball.state.over + 1 }
  const key = next && `${next.innings}-${next.over}`
  useEffect(() => { setNote('') }, [key])
  useEffect(() => {
    api('/matches/demo/leaderboard').then(d => setRows(d.leaderboard)).catch(() => {})
  }, [ball?.state.over, ball?.state.innings])
  const pick = bucket => run(async () => {
    await api('/matches/demo/predictions', { ...next, bucket }, token)
    setNote(`Saved: ${bucket} runs in over ${next.over}.`)
  })
  return (
    <div className="stack">
      {next && next.over <= 20 ? <>
        <h2>Runs in over {next.over}?</h2>
        <div className="row">{['0-5', '6-10', '11+'].map(b =>
          <button key={b} disabled={busy} onClick={() => pick(b)}>{b}</button>)}</div>
      </> : <p>Predictions open again with the next innings.</p>}
      <p role="status">{note}</p>
      <h2>Leaderboard</h2>
      {!rows ? <p>Loading leaderboard…</p> : !rows.length ? <p>No predictions yet. Make the first one.</p> :
        <ol>{rows.map(r => <li key={r.user_id}><span>{r.name}</span><b>{r.points}</b></li>)}</ol>}
    </div>
  )
}

function Chat({ messages, token, onExpired }) {
  const [text, setText] = useState('')
  const { note, busy, run } = useSend(onExpired)
  const send = e => {
    e.preventDefault()
    run(async () => { await api('/matches/demo/chat', { text }, token); setText('') })
  }
  return (
    <div className="stack">
      {!messages.length && <p>No messages yet. Say something about the match.</p>}
      <ul className="scroll" role="log" aria-label="Fan chat">
        {[...messages].reverse().map(m => <li key={m.id}><b>{m.name}</b><span>{m.text}</span></li>)}
      </ul>
      <form className="row" onSubmit={send}>
        <input aria-label="Message" value={text} onChange={e => setText(e.target.value)} required maxLength={300} />
        <button disabled={busy}>Send</button>
      </form>
      <p role="alert" className="error">{note}</p>
    </div>
  )
}

function Ask({ token, onExpired }) {
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState('')
  const { note, busy, run } = useSend(onExpired)
  const send = e => {
    e.preventDefault()
    setAnswer('')
    run(async () => setAnswer((await api('/matches/demo/ask', { question }, token)).answer))
  }
  return (
    <form className="stack" onSubmit={send}>
      <label>Ask the match
        <input value={question} onChange={e => setQuestion(e.target.value)} placeholder="Who is the top scorer?" required maxLength={300} />
      </label>
      <button disabled={busy}>{busy ? 'Checking the scorebook…' : 'Ask'}</button>
      <p role="status">{answer}</p>
      <p role="alert" className="error">{note}</p>
    </form>
  )
}

export default function App() {
  const { balls, chat, online } = useLive('demo')
  const [auth, setAuth] = useState(() => { try { return JSON.parse(localStorage.getItem('auth')) } catch { return null } })
  const [tab, setTab] = useState('Balls')
  const save = a => { setAuth(a); a ? localStorage.setItem('auth', JSON.stringify(a)) : localStorage.removeItem('auth') }
  const ball = balls.at(-1)
  const over = balls.filter(b => ball && b.cycle === ball.cycle && b.innings === ball.innings && b.over === ball.over)
  const session = { token: auth?.token, onExpired: () => save(null) }
    const bowl = () => api('/matches/demo/simulate', {}, auth.token)
    .catch(e => e.status === 401 ? save(null) : alert(e.message))
  return (
    <main>
      <header>
        <h1>Mumbai Strikers vs Hyderabad Chargers</h1>
        <p role="status">{online ? 'Live' : 'Reconnecting…'}</p>
                {auth?.user.role === 'admin' && <button onClick={bowl}>Bowl a ball</button>}
        {auth && <button className="link" onClick={() => save(null)}>Log out</button>}
      </header>
      <section className="board" aria-label="Scoreboard">
        {!ball ? <p>Waiting for the first ball…</p> : <>
          <p className="score">{ball.score.runs}/{ball.score.wickets}</p>
          <p>{ball.innings === 1 ? 'Strikers' : 'Chargers'}, {ball.score.overs} overs. Run rate {ball.score.run_rate}.
            {ball.score.target && ` Target ${ball.score.target}.`}</p>
          <div className="over" aria-label={`This over: ${over.map(label).join(', ')}`}>{over.map(b => <Disc key={b.seq} b={b} />)}</div>
        </>}
        <p className="sr" aria-live="assertive">{ball?.wicket ? `Wicket. ${ball.batter} is out.` : ''}</p>
      </section>
      <nav>{['Balls', 'Predict', 'Chat', 'Ask'].map(t =>
        <button key={t} aria-pressed={tab === t} onClick={() => setTab(t)}>{t}</button>)}</nav>
      {tab === 'Balls' ? <ul className="feed">
        {[...balls].reverse().map(b => <li key={b.seq}>
          <Disc b={b} />
          <div><b>{b.score.overs}, {b.bowler} to {b.batter}</b>
            <p>{b.commentary || 'Commentary on its way…'}</p></div>
        </li>)}
      </ul> : !auth ? <Auth onDone={save} />
        : tab === 'Predict' ? <Predict ball={ball} {...session} />
        : tab === 'Chat' ? <Chat messages={chat} {...session} />
        : <Ask {...session} />}
    </main>
  )
}
