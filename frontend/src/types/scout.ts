export interface SkillCount {
  skill: string;
  posting_count: number;
  share_pct: number;
}

export interface Insight {
  dimension: "Demand" | "Compensation" | "Skills";
  claim: string;
  confidence: "High" | "Medium" | "Low";
  evidence_count: number;
  rationale: string;
}

export interface MarketBrief {
  career_pages?: Array<{
    title: string;
    url: string;
    matches: string[];
    excerpt: string;
    related_url?: string | null;
    company_url?: string | null;
    company_context?: string | null;
  }>;
  role: string;
  location: string;
  currency: string;
  summary: string;
  demand: {
    total_relevant_postings: number;
    recent_7d: number;
    recent_30d: number;
    top_employers: { company: string; count: number }[];
  };
  compensation: {
    currency: string;
    period: string;
    disclosed_count: number;
    disclosed_share_pct: number;
    min_salary: number | null;
    p25_salary: number | null;
    median_salary: number | null;
    p75_salary: number | null;
    max_salary: number | null;
  };
  top_skills: SkillCount[];
  insights: Insight[];
  recommendations: {
    suggested_title: string;
    salary_band: string;
    top_skills_to_lead: string[];
    job_description_notes: string;
  };
  hiring_outlook: {
    rating: "Favourable" | "Competitive" | "Hard to fill";
    reason: string;
  };
  run_notes: {
    questions_asked: string[];
    answers_given: string[];
    postings_fetched_raw: number;
    postings_analysed: number;
    retries_used: number;
    data_sources: string[];
    assumptions: string[];
  };
}

export interface NormalizedPosting {
  id: string;
  title: string;
  company: string;
  location: string;
  created_at: string;
  annual_salary_target: number | null;
  salary_is_predicted: boolean;
  url: string;
  source: string;
}

export interface InterruptPayload {
  type: "clarification_needed" | "plan_approval";
  reasoning?: string;
  questions?: string[];
  search_plan?: {
    title_variants: string[];
    location: string;
    country_code: string;
    date_days: number;
    target_postings: number;
  };
}

export interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  text?: string;
  steps?: { node: string; label: string }[];
  interrupt?: InterruptPayload;
  brief?: MarketBrief;
  briefMarkdown?: string;
  postings?: NormalizedPosting[];
  error?: string;
  isStreaming?: boolean;
}
