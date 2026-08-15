"use client";

import type { AICapabilities, AIChatResponse, AIHistory } from "@aurum/shared-types";
import { Panel, StatusBadge } from "@aurum/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, BrainCircuit, DatabaseZap, LockKeyhole, MessagesSquare, ShieldCheck, Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";

import { AIAnswerPanel, AIHistoryPanel } from "@/components/ai-panels";
import { ApiError, apiRequest } from "@/lib/api";

export function AICommandCenter() {
  const [question, setQuestion] = useState("");
  const [answers, setAnswers] = useState<AIChatResponse[]>([]);
  const queryClient = useQueryClient();
  const capabilities = useQuery({
    queryKey: ["ai", "capabilities"],
    queryFn: () => apiRequest<AICapabilities>("/ai/capabilities"),
  });
  const history = useQuery({
    queryKey: ["ai", "history"],
    queryFn: () => apiRequest<AIHistory>("/ai/history?limit=20"),
  });
  const mutation = useMutation({
    mutationFn: (value: string) => apiRequest<AIChatResponse>("/ai/chat", {
      method: "POST",
      body: JSON.stringify({ question: value }),
    }),
    onSuccess: (answer) => {
      setAnswers((items) => [...items, answer]);
      setQuestion("");
      void queryClient.invalidateQueries({ queryKey: ["ai", "history"] });
    },
  });

  function ask(value: string) {
    const normalized = value.trim();
    if (normalized.length >= 3 && !mutation.isPending) mutation.mutate(normalized);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    ask(question);
  }

  const error = mutation.error instanceof ApiError ? mutation.error.message : mutation.isError ? "The analyst could not complete this request." : null;
  const providerAvailable = capabilities.data?.provider_status === "AVAILABLE";

  return (
    <div className="ai-command-center">
      <header className="page-header ai-page-header">
        <div><span className="eyebrow">MARKET WORKSPACE / TOOL-GROUNDED ANALYST</span><h1>Ask Market AI</h1><p>One disciplined analyst over deterministic market engines, with every source and limitation visible.</p></div>
        <div className="page-header__status"><StatusBadge tone="info">ENGINE V8.0.0</StatusBadge><StatusBadge tone={providerAvailable ? "positive" : "warning"}>{providerAvailable ? "AI PROVIDER" : "DETERMINISTIC MODE"}</StatusBadge><StatusBadge tone="positive">AUDIT READY</StatusBadge></div>
      </header>

      <div className="ai-command-grid">
        <div className="ai-conversation">
          {!answers.length ? (
            <Panel className="ai-welcome">
              <div className="ai-welcome__orb"><BrainCircuit size={27} /></div>
              <span className="eyebrow">EVIDENCE FIRST / LANGUAGE SECOND</span>
              <h2>What do you want to understand?</h2>
              <p>Ask about Gold, NIFTY, market breadth, sector strength, structure, liquidity, breakouts, move attribution, or ranked setups.</p>
              <div className="ai-suggestions">
                {(capabilities.data?.suggested_questions ?? ["Gold abhi kaisa hai?", "NIFTY market breadth kaisi hai?", "Best setup kya hai?", "RELIANCE ka current structure explain karo."]).map((item) => <button key={item} onClick={() => ask(item)} type="button"><Sparkles size={13} /><span>{item}</span></button>)}
              </div>
              <div className="ai-trust-row"><span><DatabaseZap size={14} />Backend tools first</span><span><ShieldCheck size={14} />Sources cited</span><span><LockKeyhole size={14} />No invented data</span></div>
            </Panel>
          ) : answers.map((answer) => <AIAnswerPanel answer={answer} key={answer.analysis_id} />)}

          <form className="ai-composer" onSubmit={submit}>
            <div><BrainCircuit size={17} /><textarea aria-label="Ask Market AI" maxLength={1000} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask about current market state, a move, setup, structure, liquidity, breadth…" rows={2} value={question} /></div>
            <button aria-label="Send market question" disabled={mutation.isPending || question.trim().length < 3} type="submit">{mutation.isPending ? <span className="ai-loading-dot" /> : <ArrowUp size={18} />}</button>
          </form>
          {error ? <div className="service-error ai-error"><MessagesSquare size={18} /><div><strong>Analysis unavailable</strong><span>{error} No answer was substituted.</span></div></div> : null}
        </div>

        <aside className="ai-side-rail">
          <Panel className="ai-capability-panel">
            <div className="ai-side-heading"><div><span className="eyebrow">ANALYST MODE</span><h3>{providerAvailable ? "Authorized provider" : "Deterministic synthesis"}</h3></div><BrainCircuit size={18} /></div>
            <p>{providerAvailable ? `${capabilities.data?.provider} / ${capabilities.data?.model}` : "No authorized model provider is configured. Answers remain structured tool synthesis and are never mislabeled as AI output."}</p>
            <div className="ai-capability-stats"><div><span>TOOLS</span><strong>{capabilities.data?.tools.length ?? 12}</strong></div><div><span>MODE</span><strong>{providerAvailable ? "AI" : "DET"}</strong></div></div>
            <div className="ai-tool-cloud">{capabilities.data?.tools.slice(0, 8).map((item) => <span key={item}>{item.replaceAll("get_", "").replaceAll("_", " ")}</span>)}</div>
          </Panel>
          <AIHistoryPanel items={history.data?.items ?? []} />
          <Panel className="ai-boundary-card"><ShieldCheck size={18} /><div><span className="eyebrow">ANALYSIS BOUNDARY</span><h3>Facts stay deterministic</h3><p>The language layer explains normalized state. It cannot create prices, signals, news, breadth, structure, liquidity, or confidence.</p></div></Panel>
        </aside>
      </div>
    </div>
  );
}
