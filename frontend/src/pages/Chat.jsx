import { useEffect, useRef, useState } from "react";
import { ArrowUp, Plus, ShieldCheck, Bot, UserRound, LoaderCircle } from "lucide-react";
import { getHistory, getKnownSessions, secureChat, setSessionTitle, startNewSession, switchSession, getSessionId } from "../services/api";

export default function Chat() {
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [historyUnavailable, setHistoryUnavailable] = useState(false);
  const [sessions, setSessions] = useState(() => getKnownSessions());
  const [activeSession, setActiveSession] = useState(() => getSessionId());
  const endRef = useRef(null);
  const historyRequest = useRef(0);
  const interacted = useRef(false);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, busy]);
  useEffect(() => {
    const requestId = ++historyRequest.current;
    interacted.current = false;
    getHistory(activeSession).then((data) => {
      if (requestId === historyRequest.current) setHistoryUnavailable(data.status === "unavailable");
      if (requestId === historyRequest.current && !interacted.current && data.status === "success") setMessages(data.records.filter((r) => r.input_security).reverse().flatMap((r) => [
        { role: "user", content: r.prompt, created_at: r.created_at },
        { role: "assistant", content: r.assistant_response, status: r.status, input_security: r.input_security, output_security: r.output_security, model: r.model, created_at: r.created_at },
      ]));
    }).catch(() => {});
  }, [activeSession]);
  const send = async (retryText = text) => {
    if (!retryText.trim() || busy) return;
    const prompt = retryText.trim(); interacted.current = true; setText(""); setError(""); setBusy(true);
    if (!messages.length) {
      const currentId = getSessionId();
      setSessionTitle(currentId, prompt);
      setSessions(getKnownSessions());
    }
    setMessages((old) => [...old, { role: "user", content: prompt, created_at: new Date().toISOString() }]);
    try {
      const result = await secureChat(prompt);
      setMessages((old) => [...old, { role: "assistant", ...result, content: result.assistant_response, created_at: new Date().toISOString() }]);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Chat request failed.");
      setMessages((old) => [...old, { role: "error", content: prompt }]);
    } finally { setBusy(false); }
  };
  const newChat = () => { const id = startNewSession(); setActiveSession(id); setSessions(getKnownSessions()); setMessages([]); setError(""); setText(""); };
  const selectSession = (id) => { interacted.current = false; switchSession(id); setActiveSession(id); setMessages([]); setError(""); };
  return <main className="mx-auto flex min-h-[calc(100vh-4rem)] max-w-7xl gap-5 px-4 py-5 sm:px-6">
    <aside className="hidden w-64 shrink-0 rounded-2xl border border-slate-200 bg-white p-4 md:block">
      <button onClick={newChat} className="flex w-full items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"><Plus size={17}/> New chat</button>
      <div className="mt-6 text-xs font-semibold uppercase tracking-wide text-slate-400">Conversations</div>
      <div className="mt-3 space-y-1">{sessions.map((session) => <button key={session.id} onClick={() => selectSession(session.id)} className={`w-full truncate rounded-lg px-3 py-2 text-left text-sm ${session.id === activeSession ? "bg-slate-100 font-medium text-slate-800" : "text-slate-500 hover:bg-slate-50"}`}>{session.title}</button>)}</div>
      <p className="mt-5 text-xs leading-5 text-slate-400">Conversation history is stored for up to seven days when Redis is available.</p>
    </aside>
    <section className="flex min-w-0 flex-1 flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <header className="flex items-center justify-between border-b border-slate-100 px-5 py-4"><div><h1 className="font-semibold text-slate-900">SecureLLM Chat</h1><p className="mt-1 text-xs text-slate-500">Local model · every prompt and response is screened</p></div><span className="flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-700"><ShieldCheck size={15}/> Gateway protected</span></header>
      {historyUnavailable && <p className="border-b border-amber-100 bg-amber-50 px-5 py-2 text-xs text-amber-800">History storage is unavailable. Chat generation can continue, but this conversation will not be saved.</p>}
      <div className="flex-1 space-y-5 overflow-y-auto p-4 sm:p-7">
        {messages.length === 0 && <div className="flex min-h-[50vh] flex-col items-center justify-center text-center"><div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-slate-900 text-white"><Bot/></div><h2 className="mt-5 text-xl font-semibold text-slate-900">What can I help you with?</h2><p className="mt-2 max-w-md text-sm leading-6 text-slate-500">Ask a question. SecureLLM checks your prompt, generates a local answer, then checks the response before showing it.</p><div className="mt-6 rounded-xl bg-slate-50 px-4 py-3 text-left text-sm text-slate-600">Try: Explain Java OOP concepts with examples.</div></div>}
        {messages.map((m, i) => <article key={`${i}-${m.created_at}`} className={`flex gap-3 ${m.role === "user" ? "justify-end" : "justify-start"}`}>
          {m.role !== "user" && <div className={`mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${m.status === "blocked" ? "bg-amber-100 text-amber-700" : "bg-slate-900 text-white"}`}><Bot size={17}/></div>}
          <div className={`max-w-[85%] rounded-2xl px-4 py-3 ${m.role === "user" ? "bg-slate-900 text-white" : m.status === "blocked" ? "border border-amber-200 bg-amber-50 text-amber-900" : "bg-slate-50 text-slate-800"}`}>
            {m.role === "user" ? <><p className="whitespace-pre-wrap text-sm leading-6">{m.content}</p><time className="mt-2 block text-right text-[10px] opacity-60">{new Date(m.created_at).toLocaleTimeString()}</time></> : m.role === "error" ? <div><p className="text-sm">Generation failed. Your prompt was retained in this view.</p><button className="mt-2 text-xs font-semibold underline" onClick={() => send(m.content)}>Retry</button></div> : <><p className="whitespace-pre-wrap text-sm leading-6">{m.status === "blocked" ? `Security block (${m.stage}): ${m.reason}` : m.content}</p>{m.status === "completed" && <p className="mt-2 text-[10px] text-slate-400">{m.model} · response screened</p>}<SecurityDetails input={m.input_security} output={m.output_security}/></>}
          </div>
          {m.role === "user" && <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600"><UserRound size={16}/></div>}
        </article>)}
        {busy && <div className="flex items-center gap-3 text-sm text-slate-500"><LoaderCircle className="animate-spin" size={18}/> Checking prompt and generating with local model…</div>}
        <div ref={endRef}/>
      </div>
      <div className="border-t border-slate-100 p-4 sm:px-6"><form onSubmit={(e) => { e.preventDefault(); send(); }} className="flex items-end gap-3 rounded-2xl border border-slate-200 bg-white p-2 shadow-sm"><textarea aria-label="Message" rows="1" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} placeholder="Message SecureLLM…" className="max-h-40 min-h-11 flex-1 resize-y px-3 py-2 text-sm outline-none"/><button aria-label="Send message" disabled={busy || !text.trim()} className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-900 text-white disabled:opacity-40"><ArrowUp size={18}/></button></form><p className="mt-2 text-center text-[10px] text-slate-400">Enter to send · Shift + Enter for a new line</p>{error && <p role="alert" className="mt-2 text-center text-xs text-red-600">{error}</p>}</div>
    </section>
  </main>;
}

function SecurityDetails({ input, output }) {
  if (!input) return null;
  const view = (name, data) => data && <div className="mt-2 border-t border-current/10 pt-2"><p className="font-semibold">{name}: {data.allowed ? "Allowed" : "Blocked"} · {data.overall_score}% risk</p><p className="mt-1">{data.results?.filter((x) => x.detected).map((x) => `${x.category} (${x.severity})`).join(", ") || "No categories detected"}</p></div>;
  return <details className="mt-3 text-[11px] opacity-80"><summary className="cursor-pointer font-medium">Security analysis</summary>{view("Input", input)}{view("Output", output)}</details>;
}
