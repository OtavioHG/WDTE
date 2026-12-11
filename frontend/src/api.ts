import { useEffect, useState } from 'react'

export type Origin = 'LIVE' | 'IMPORT' | 'MOCK'
export type Score = { points: number; max: number; reason: string; url?: string; base_max?: number }
export type Opportunity = {
  id: number; title: string; score: number; confidence: number; priority: string; frequency: number;
  provisional: number; potential: number; origin: Origin; favorite: number; selected: number;
  generated_at: string; detail: {
    problem: string; category: string; audience: string; solution: string; differentials: string;
    business_model: string; technologies: string[]; difficulty: string; effort_hours: number;
    risks: string[]; validation: string[]; mvp: string[]; score_breakdown: Record<string, Score>;
    fit: { interesse: boolean; executavel: boolean; competencias_em_comum: string[]; competencias_faltantes?: string[];
      semanas_estimadas: number | null; custo: string };
    provisional?: boolean; potential?: number; competitors_known?: number; evidence_kinds?: string[];
    scores?: Record<string, number | null>;
  };
}
export type AiUsage = { calls: number; prompt_tokens: number; completion_tokens: number;
  total_tokens: number; avg_latency_ms: number; cache_hits: number; window_days: number;
  by_model: { model: string; calls: number; prompt: number; completion: number }[] }
export type TaskItem = { id: number; kind: string; status: string; created_at: string;
  attempts: number; error: string; available_at: string | null }
export type QueueState = { pending: number; items: TaskItem[] }
export type Evidence = { id: number; title: string; url: string; excerpt: string; origin: Origin;
  published_at: string | null; language: string; source_id: string; detector?: string; detector_model?: string | null }
export type Competitor = { id: number; opportunity_id: number; name: string; url: string; price: string;
  notes: string; title: string; origin: Origin }
export type OpportunityDetail = Opportunity & { evidence: Evidence[]; competitors: Competitor[] }
export type Source = { id: string; label: string; kind: string; status: string;
  config: { url?: string; query?: string; business_unit_id?: string; repos?: string[]; labels?: string[]; min_reactions?: number };
  checked_at: string | null;
  last_success: string | null; message: string; configured: boolean; retry_at: number | null }
export type Overview = { origins: Partial<Record<Origin, { documents: number; problems: number }>>;
  buckets: { origin: Origin; priority: string; total: number }[]; connectors: Record<string, number>;
  pending: number; updated_at: string }
export type Page<T> = { items: T[]; total: number; size: number; page: number }
export type Problem = { document_id: number; cluster_id: number; title: string; excerpt: string;
  kind: string; language: string; origin: Origin; source_id: string; url: string }
export type Report = { id: number; period: 'daily' | 'weekly'; created_at: string; body: string }

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch('/api/' + path, options)
  const data = await response.json()
  if (!response.ok) throw new Error(data.error || 'Falha na conexão com o WDTE.')
  return data as T
}

export function mutate<T>(path: string, data: unknown = {}, method = 'POST') {
  return api<T>(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })
}

export function useApi<T>(path: string, revision = 0) {
  const [state, setState] = useState<{ data?: T; error?: string; loading: boolean }>({ loading: true })
  useEffect(() => {
    const signal = new AbortController()
    setState({ loading: true })
    api<T>(path, { signal: signal.signal }).then(data => setState({ data, loading: false })).catch(error => {
      if (!signal.signal.aborted) setState({ error: error.message, loading: false })
    })
    return () => signal.abort()
  }, [path, revision])
  return state
}
