"use client";

import React, { useEffect, useRef, useState } from "react";
import { ArrowUp, Bot, Check, Compass, Loader2, PanelLeftClose, PanelLeftOpen, Plus, SlidersHorizontal, Sparkles, User } from "lucide-react";
import { BriefCard } from "@/components/BriefCard";
import { PlanReviewCard } from "@/components/PlanReviewCard";
import type { ChatTurn, InterruptPayload } from "@/types/scout";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ||
  (typeof window !== "undefined" &&
  (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1")
    ? "http://127.0.0.1:8000"
    : "");

const PRESETS = [
  "Data Analyst, Bangalore",
  "Engineer, Texas",
  "Senior Backend Engineer, Austin TX",
];

export default function ScoutWorkspace() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [userId, setUserId] = useState("default_user");

  useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth >= 768) {
      setSidebarOpen(true);
    }
  }, []);
  const [savedCurrency, setSavedCurrency] = useState<string | null>(null);
  const [requirePlanApproval, setRequirePlanApproval] = useState(false);

  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [threadId, setThreadId] = useState<string | null>(null);
  const [pendingInterrupt, setPendingInterrupt] = useState<InterruptPayload | null>(null);
  const [input, setInput] = useState("");
  const [isRunning, setIsRunning] = useState(false);

  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns]);

  useEffect(() => {
    const timer = setTimeout(() => {
      fetch(`${API_BASE}/api/preferences/${encodeURIComponent(userId || "default_user")}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => setSavedCurrency(d?.preferences?.currency || null))
        .catch(() => setSavedCurrency(null));
    }, 350);
    return () => clearTimeout(timer);
  }, [userId, turns.length, isRunning]);

  async function consumeSSE(url: string, body: Record<string, unknown>, assistantTurnId: string) {
    setIsRunning(true);
    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!resp.ok || !resp.body) {
        throw new Error(`HTTP ${resp.status} from backend`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";

        for (const frame of frames) {
          let eventType = "message";
          let dataLine = "";
          for (const line of frame.split("\n")) {
            if (line.startsWith("event: ")) eventType = line.slice(7).trim();
            if (line.startsWith("data: ")) dataLine += line.slice(6);
          }
          if (!dataLine) continue;
          const payload = JSON.parse(dataLine);

          if (eventType === "step") {
            setTurns((prev) =>
              prev.map((t) =>
                t.id === assistantTurnId
                  ? { ...t, steps: [...(t.steps || []), { node: payload.node, label: payload.label }] }
                  : t
              )
            );
          } else if (eventType === "interrupt") {
            setThreadId(payload.thread_id);
            setPendingInterrupt(payload.interrupt);
            setTurns((prev) =>
              prev.map((t) =>
                t.id === assistantTurnId ? { ...t, isStreaming: false, interrupt: payload.interrupt } : t
              )
            );
          } else if (eventType === "brief") {
            setThreadId(payload.thread_id);
            setPendingInterrupt(null);
            setTurns((prev) =>
              prev.map((t) =>
                t.id === assistantTurnId
                  ? {
                      ...t,
                      isStreaming: false,
                      brief: payload.brief,
                      briefMarkdown: payload.brief_markdown,
                      postings: payload.postings || [],
                    }
                  : t
              )
            );
          } else if (eventType === "error") {
            setPendingInterrupt(null);
            setTurns((prev) =>
              prev.map((t) =>
                t.id === assistantTurnId ? { ...t, isStreaming: false, error: payload.message } : t
              )
            );
          }
        }
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to connect to FastAPI backend";
      setTurns((prev) =>
        prev.map((t) => (t.id === assistantTurnId ? { ...t, isStreaming: false, error: msg } : t))
      );
    } finally {
      setIsRunning(false);
    }
  }

  async function handleSend(textOverride?: string) {
    const text = (textOverride ?? input).trim();
    if (!text || isRunning) return;
    setInput("");

    const userTurn: ChatTurn = { id: `u-${Date.now()}`, role: "user", text };
    const assistantId = `a-${Date.now() + 1}`;
    const assistantTurn: ChatTurn = { id: assistantId, role: "assistant", steps: [], isStreaming: true };
    setTurns((prev) => [...prev, userTurn, assistantTurn]);

    if (pendingInterrupt?.type === "clarification_needed" && threadId) {
      const questions = pendingInterrupt.questions || [];
      const parts = text
        .replace(/;/g, "\n")
        .split(/\n|,/)
        .map((s) => s.trim())
        .filter(Boolean);
      const answers = parts.length === questions.length ? parts : [text];
      setPendingInterrupt(null);
      await consumeSSE(
        `${API_BASE}/api/scout/resume`,
        { thread_id: threadId, user_id: userId, resume_payload: { answers } },
        assistantId
      );
    } else {
      const newTid = `web-${crypto.randomUUID().slice(0, 8)}`;
      setThreadId(newTid);
      setPendingInterrupt(null);
      await consumeSSE(
        `${API_BASE}/api/scout/stream`,
        {
          query: text,
          thread_id: newTid,
          user_id: userId,
          require_plan_approval: requirePlanApproval,
        },
        assistantId
      );
    }
  }

  async function handlePlanResume(resumePayload: Record<string, unknown>) {
    if (!threadId || isRunning) return;
    setPendingInterrupt(null);
    const assistantId = `a-${Date.now()}`;
    setTurns((prev) => [...prev, { id: assistantId, role: "assistant", steps: [], isStreaming: true }]);
    await consumeSSE(
      `${API_BASE}/api/scout/resume`,
      { thread_id: threadId, user_id: userId, resume_payload: resumePayload },
      assistantId
    );
  }

  function startNewChat() {
    if (isRunning) return;
    setTurns([]);
    setThreadId(null);
    setPendingInterrupt(null);
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setSidebarOpen(false);
    }
  }

  return (
    <div className="relative flex h-dvh overflow-hidden text-[#171717]">
      {/* Mobile backdrop */}
      {sidebarOpen && (
        <div
          onClick={() => setSidebarOpen(false)}
          className="fixed inset-0 z-30 bg-black/30 backdrop-blur-[1px] md:hidden"
        />
      )}

      {/* Sidebar (overlay drawer on mobile, static panel on md+) */}
      {sidebarOpen && (
        <aside className="fixed inset-y-0 left-0 z-40 flex w-72 shrink-0 flex-col border-r-[1.5px] border-[#191a23] bg-white p-4 shadow-xl md:static md:z-auto md:shadow-none">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-bold text-[#171717]">
              <div className="flex h-8 w-8 items-center justify-center rounded-xl border-[1.5px] border-[#191a23] bg-[#8b5cf6] shadow-[2px_2px_0_#191a23]">
                <Compass className="h-4 w-4 text-white" />
              </div>
              <span className="text-base tracking-tight">Market Scout</span>
            </div>
            <button
              onClick={() => setSidebarOpen(false)}
              className="rounded-lg p-1.5 text-[#525252] hover:bg-[#f3eefc] hover:text-[#171717]"
            >
              <PanelLeftClose className="h-4 w-4" />
            </button>
          </div>

          <button
            onClick={startNewChat}
            className="sj-btn mt-4 flex w-full items-center justify-center gap-2 rounded-xl bg-[#8b5cf6] px-3 py-2.5 text-sm font-bold text-white hover:bg-[#6d28d9]"
          >
            <Plus className="h-4 w-4" /> New Scout
          </button>

          <div className="mt-6 space-y-4 text-xs">
            <div>
              <label className="font-bold text-[#525252]">Workspace Profile</label>
              <input
                value={userId}
                onChange={(e) => setUserId(e.target.value)}
                className="mt-1.5 w-full rounded-xl border-[1.5px] border-[#191a23] bg-[#faf5fe] px-3 py-2 text-xs font-medium text-[#171717] focus:outline-none focus:ring-2 focus:ring-[#8b5cf6]"
              />
              {savedCurrency && (
                <div className="mt-2 inline-flex items-center gap-1 rounded-full border border-[#191a23] bg-[#d0fae4] px-2.5 py-0.5 text-[11px] font-bold text-[#065f46]">
                  Saved currency: {savedCurrency}
                </div>
              )}
            </div>
          </div>

          <div className="mt-auto border-t-[1.5px] border-[#e6e2ec] pt-3 text-[11px] font-medium text-[#8a8494]">
            Talent Market Intelligence
          </div>
        </aside>
      )}

      {/* Main Chat Area */}
      <main className="relative flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top bar */}
        <header className="flex h-14 shrink-0 items-center justify-between border-b-[1.5px] border-[#191a23] bg-white/90 px-3 backdrop-blur sm:px-4">
          <div className="flex min-w-0 items-center gap-2 sm:gap-2.5">
            {!sidebarOpen && (
              <button
                onClick={() => setSidebarOpen(true)}
                aria-label="Open sidebar"
                className="rounded-lg p-1.5 text-[#525252] hover:bg-[#f3eefc] hover:text-[#171717]"
              >
                <PanelLeftOpen className="h-4 w-4" />
              </button>
            )}
            <span className="truncate text-sm font-bold tracking-tight text-[#171717]">Talent Market Scout</span>
            <span className="hidden rounded-full border border-[#191a23] bg-[#f3eefc] px-2.5 py-0.5 text-[11px] font-bold text-[#6d28d9] sm:inline-block">
              AI Agent
            </span>
          </div>
        </header>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-3 py-4 sm:px-4 sm:py-6">
          <div className="mx-auto max-w-4xl space-y-6">
            {turns.length === 0 && (
              <div className="space-y-10 py-8">
                {/* Studojo-style Hero */}
                <div className="text-center">
                  <div className="inline-flex items-center gap-1.5 rounded-full border-[1.5px] border-[#191a23] bg-[#f3eefc] px-3.5 py-1 text-xs font-bold text-[#6d28d9] shadow-[2px_2px_0_#191a23]">
                    <Sparkles className="h-3.5 w-3.5" /> Talent Market Intelligence
                  </div>
                  <h1 className="mx-auto mt-5 max-w-2xl text-3xl font-extrabold tracking-tight text-[#171717] sm:text-5xl sm:leading-[1.1]">
                    Evidence-backed hiring briefs{" "}
                    <span className="inline-block rounded-xl border-[1.5px] border-[#191a23] bg-[#d0fae4] px-2.5 py-0.5 text-[#065f46] shadow-[2px_2px_0_#191a23]">
                      in seconds.
                    </span>
                  </h1>
                  <p className="mx-auto mt-4 max-w-xl text-sm font-medium leading-relaxed text-[#525252] sm:text-base">
                    Stop researching job boards by hand. Ask for any role and location to get live posting volume, normalized pay bands, top skills, and a client-ready brief.
                  </p>
                  <div className="mt-7 flex flex-wrap justify-center gap-3">
                    {PRESETS.map((p) => (
                      <button
                        key={p}
                        onClick={() => handleSend(p)}
                        className="sj-btn rounded-full bg-white px-4 py-2 text-xs font-bold text-[#171717] hover:bg-[#f3eefc]"
                      >
                        Try &ldquo;{p}&rdquo; →
                      </button>
                    ))}
                  </div>
                </div>

                {/* 3-Step How It Works Strip */}
                <div>
                  <div className="mb-3 text-center text-xs font-bold uppercase tracking-wider text-[#8a8494]">
                    How the Agent Works
                  </div>
                  <div className="grid gap-4 sm:grid-cols-3">
                    <div className="sj-card rounded-2xl p-4">
                      <span className="inline-block rounded-lg border border-[#191a23] bg-[#f3eefc] px-2 py-0.5 font-mono text-xs font-bold text-[#6d28d9]">
                        01
                      </span>
                      <h3 className="mt-2.5 text-sm font-bold text-[#171717]">Smart Clarification</h3>
                      <p className="mt-1 text-xs leading-relaxed text-[#525252]">
                        Clear requests run straight through. Broad ones (like &ldquo;Engineer, Texas&rdquo;) pause with 1–3 targeted questions.
                      </p>
                    </div>
                    <div className="sj-card rounded-2xl p-4">
                      <span className="inline-block rounded-lg border border-[#191a23] bg-[#fef3c7] px-2 py-0.5 font-mono text-xs font-bold text-[#92400e]">
                        02
                      </span>
                      <h3 className="mt-2.5 text-sm font-bold text-[#171717]">Live Market Gathering</h3>
                      <p className="mt-1 text-xs leading-relaxed text-[#525252]">
                        Fetches real job postings, removes agency duplicates, and automatically broadens thin searches up to twice.
                      </p>
                    </div>
                    <div className="sj-card rounded-2xl p-4">
                      <span className="inline-block rounded-lg border border-[#191a23] bg-[#d0fae4] px-2 py-0.5 font-mono text-xs font-bold text-[#065f46]">
                        03
                      </span>
                      <h3 className="mt-2.5 text-sm font-bold text-[#171717]">Verified Market Brief</h3>
                      <p className="mt-1 text-xs leading-relaxed text-[#525252]">
                        Computes median &amp; IQR pay deterministically, tags every insight with confidence, and exports JSON &amp; Markdown.
                      </p>
                    </div>
                  </div>
                </div>

                {/* What's Inside Every Brief */}
                <div className="sj-card-soft rounded-2xl p-5">
                  <div className="text-xs font-bold uppercase tracking-wider text-[#6d28d9]">
                    What You Get in Every Brief
                  </div>
                  <div className="mt-3 grid gap-3 text-xs sm:grid-cols-3">
                    <div className="rounded-xl border border-[#191a23]/20 bg-white p-3">
                      <div className="font-bold text-[#171717]">Demand &amp; Employers</div>
                      <div className="mt-1 text-[#525252]">Active posting count, 7d/30d recency, and top hiring companies.</div>
                    </div>
                    <div className="rounded-xl border border-[#191a23]/20 bg-white p-3">
                      <div className="font-bold text-[#171717]">Normalized Pay Bands</div>
                      <div className="mt-1 text-[#525252]">Employer-disclosed share, median, and middle 50% (IQR) in one currency.</div>
                    </div>
                    <div className="rounded-xl border border-[#191a23]/20 bg-white p-3">
                      <div className="font-bold text-[#171717]">Skills &amp; Outlook</div>
                      <div className="mt-1 text-[#525252]">Merged skill frequencies + Favourable / Competitive / Hard to fill rating.</div>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {turns.map((turn, idx) => (
              <div key={turn.id} className={`flex gap-2.5 sm:gap-3.5 ${turn.role === "user" ? "justify-end" : "justify-start"}`}>
                {turn.role === "assistant" && (
                  <div className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-xl border-[1.5px] border-[#191a23] bg-[#8b5cf6] shadow-[2px_2px_0_#191a23] sm:flex sm:h-9 sm:w-9">
                    <Bot className="h-4 w-4 text-white" />
                  </div>
                )}

                <div className={turn.role === "user" ? "max-w-[85%] sm:max-w-xl" : "min-w-0 w-full max-w-3xl"}>
                  {turn.role === "user" ? (
                    <div className="rounded-2xl rounded-tr-sm border-[1.5px] border-[#191a23] bg-[#f3eefc] px-4 py-2.5 text-sm font-semibold text-[#171717] shadow-[2px_2px_0_#191a23]">
                      {turn.text}
                    </div>
                  ) : (
                    <div className="space-y-2.5">
                      {/* Live reasoning steps */}
                      {turn.steps && turn.steps.length > 0 && (
                        <div className="rounded-xl border-[1.5px] border-[#191a23] bg-white px-3.5 py-2.5 text-xs text-[#171717] shadow-[2px_2px_0_#191a23]">
                          <div className="space-y-1">
                            {turn.steps.map((s, i) => (
                              <div key={i} className="flex items-center gap-2 font-medium">
                                <Check className="h-3.5 w-3.5 text-[#10b981]" />
                                <span>{s.label}</span>
                              </div>
                            ))}
                            {turn.isStreaming && (
                              <div className="flex items-center gap-2 font-semibold text-[#6d28d9]">
                                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                <span>Working...</span>
                              </div>
                            )}
                          </div>
                        </div>
                      )}

                      {turn.isStreaming && (!turn.steps || turn.steps.length === 0) && (
                        <div className="inline-flex items-center gap-2 rounded-xl border-[1.5px] border-[#191a23] bg-white px-3.5 py-2 text-xs font-semibold text-[#6d28d9] shadow-[2px_2px_0_#191a23]">
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          <span>Starting scout...</span>
                        </div>
                      )}

                      {turn.error && (
                        <div className="rounded-xl border-[1.5px] border-[#191a23] bg-[#fee2e2] px-4 py-3 text-sm font-semibold text-[#991b1b] shadow-[2px_2px_0_#191a23]">
                          {turn.error}
                        </div>
                      )}

                      {turn.interrupt?.type === "clarification_needed" && (
                        <div className="sj-card rounded-2xl bg-[#fef3c7] p-4 text-sm text-[#171717]">
                          <div className="text-xs font-extrabold uppercase tracking-wider text-[#92400e]">
                            Quick Clarification
                          </div>
                          {turn.interrupt.reasoning && (
                            <p className="mt-1 text-xs font-medium text-[#525252]">{turn.interrupt.reasoning}</p>
                          )}
                          <ol className="mt-2.5 list-decimal space-y-1 pl-5 text-sm font-semibold text-[#171717]">
                            {(turn.interrupt.questions || []).map((q, qi) => (
                              <li key={qi}>{q}</li>
                            ))}
                          </ol>
                          <p className="mt-2.5 text-xs font-medium text-[#92400e]">
                            Reply below (e.g. &ldquo;Backend Python Engineer in Austin, TX&rdquo;).
                          </p>
                        </div>
                      )}

                      {turn.interrupt?.type === "plan_approval" && turn.interrupt.search_plan && (
                        <PlanReviewCard
                          plan={turn.interrupt.search_plan}
                          disabled={idx !== turns.length - 1 || !pendingInterrupt}
                          onSubmit={handlePlanResume}
                        />
                      )}

                      {turn.brief && (
                        <BriefCard
                          brief={turn.brief}
                          briefMarkdown={turn.briefMarkdown || ""}
                          postings={turn.postings || []}
                        />
                      )}
                    </div>
                  )}
                </div>

                {turn.role === "user" && (
                  <div className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-xl border-[1.5px] border-[#191a23] bg-[#d0fae4] shadow-[2px_2px_0_#191a23] sm:flex sm:h-9 sm:w-9">
                    <User className="h-4 w-4 text-[#065f46]" />
                  </div>
                )}
              </div>
            ))}
            <div ref={bottomRef} />
          </div>
        </div>

        {/* Bottom-pinned Studojo-styled Prompt Bar */}
        <div className="shrink-0 border-t-[1.5px] border-[#191a23] bg-white/95 px-3 py-3 backdrop-blur sm:px-4 sm:py-3.5">
          <div className="mx-auto max-w-3xl">
            <div className="flex items-end gap-2 rounded-2xl border-[1.5px] border-[#191a23] bg-white p-2 shadow-[3px_3px_0_#191a23] focus-within:ring-2 focus-within:ring-[#8b5cf6]">
              <textarea
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleSend();
                  }
                }}
                placeholder={
                  pendingInterrupt?.type === "clarification_needed"
                    ? "Reply to the clarifying questions above..."
                    : "Ask me to scout a role and location (e.g. Data Analyst, Bangalore)..."
                }
                className="max-h-36 flex-1 resize-none bg-transparent px-3 py-2 text-sm font-medium text-[#171717] placeholder-[#8a8494] focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setRequirePlanApproval((v) => !v)}
                title="Review and edit the search plan before fetching jobs"
                className={`inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl border-[1.5px] px-2.5 text-xs font-bold transition ${
                  requirePlanApproval
                    ? "border-[#191a23] bg-[#f3eefc] text-[#6d28d9] shadow-[2px_2px_0_#191a23]"
                    : "border-[#e6e2ec] bg-[#f7f6fa] text-[#525252] hover:border-[#191a23] hover:text-[#171717]"
                }`}
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Review plan</span>
              </button>
              <button
                onClick={() => handleSend()}
                disabled={isRunning || !input.trim()}
                className="sj-btn flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#8b5cf6] text-white hover:bg-[#6d28d9] disabled:cursor-not-allowed disabled:opacity-40"
              >
                {isRunning ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowUp className="h-4 w-4" />}
              </button>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
