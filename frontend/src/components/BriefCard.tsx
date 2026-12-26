"use client";

import React, { useState } from "react";
import { Download, ExternalLink, CheckCircle2, AlertTriangle, Info } from "lucide-react";
import type { MarketBrief, NormalizedPosting } from "@/types/scout";

interface BriefCardProps {
  brief: MarketBrief;
  briefMarkdown: string;
  postings: NormalizedPosting[];
}

function formatMoney(val: number | null, currency: string): string {
  if (val === null || val === undefined) return "N/A";
  return `${currency} ${Math.round(val).toLocaleString()}`;
}

function downloadFile(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function BriefCard({ brief, briefMarkdown, postings }: BriefCardProps) {
  const [activeTab, setActiveTab] = useState<"insights" | "comp" | "postings" | "audit">("insights");

  const outlookStyles = {
    Favourable: "bg-[#d0fae4] text-[#065f46] border-[#191a23]",
    Competitive: "bg-[#fef3c7] text-[#92400e] border-[#191a23]",
    "Hard to fill": "bg-[#fee2e2] text-[#991b1b] border-[#191a23]",
  }[brief.hiring_outlook.rating];

  const confStyles = (c: "High" | "Medium" | "Low") =>
    ({
      High: "bg-[#d0fae4] text-[#065f46] border-[#191a23]",
      Medium: "bg-[#fef3c7] text-[#92400e] border-[#191a23]",
      Low: "bg-[#f3eefc] text-[#525252] border-[#191a23]",
    })[c];

  const maxSkillCount = brief.top_skills[0]?.posting_count || 1;

  return (
    <div className="sj-card mt-3 rounded-2xl p-3.5 sm:p-5">
      {/* Header + Outlook */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b-[1.5px] border-[#e6e2ec] pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h3 className="text-lg font-bold tracking-tight text-[#171717]">
              {brief.role} — {brief.location}
            </h3>
            <span className={`rounded-full border-[1.5px] px-3 py-0.5 text-xs font-bold ${outlookStyles}`}>
              {brief.hiring_outlook.rating}
            </span>
          </div>
          <p className="mt-1 text-xs font-medium text-[#525252]">{brief.hiring_outlook.reason}</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => downloadFile("market_brief.md", briefMarkdown, "text/markdown")}
            className="sj-btn inline-flex items-center gap-1.5 rounded-xl bg-[#f3eefc] px-3 py-1.5 text-xs font-semibold text-[#171717] hover:bg-[#ebe5f5]"
          >
            <Download className="h-3.5 w-3.5" /> Markdown
          </button>
          <button
            onClick={() => downloadFile("market_brief.json", JSON.stringify(brief, null, 2), "application/json")}
            className="sj-btn inline-flex items-center gap-1.5 rounded-xl bg-white px-3 py-1.5 text-xs font-semibold text-[#171717] hover:bg-[#f7f6fa]"
          >
            <Download className="h-3.5 w-3.5" /> JSON
          </button>
        </div>
      </div>

      {/* Summary */}
      <p className="mt-3.5 text-sm leading-relaxed text-[#171717]">{brief.summary}</p>

      {/* 4 KPI Cards */}
      <div className="mt-4 grid grid-cols-2 gap-2.5 sm:gap-3 lg:grid-cols-4">
        <div className="rounded-xl border-[1.5px] border-[#191a23] bg-[#faf5fe] p-3">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[#525252]">Open Postings</div>
          <div className="mt-1 font-mono text-xl font-bold text-[#171717]">
            {brief.demand.total_relevant_postings}
          </div>
          <div className="text-xs font-medium text-[#6d28d9]">{brief.demand.recent_7d} in last 7d</div>
        </div>
        <div className="rounded-xl border-[1.5px] border-[#191a23] bg-[#faf5fe] p-3">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[#525252]">Pay Disclosed</div>
          <div className="mt-1 font-mono text-xl font-bold text-[#171717]">
            {brief.compensation.disclosed_share_pct.toFixed(1)}%
          </div>
          <div className="text-xs font-medium text-[#525252]">{brief.compensation.disclosed_count} postings</div>
        </div>
        <div className="rounded-xl border-[1.5px] border-[#191a23] bg-[#faf5fe] p-3">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[#525252]">Median Annual Pay</div>
          <div className="mt-1 font-mono text-lg font-bold text-[#171717]">
            {formatMoney(brief.compensation.median_salary, brief.compensation.currency)}
          </div>
          <div className="text-xs font-medium text-[#525252]">
            {brief.compensation.p25_salary && brief.compensation.p75_salary
              ? `IQR ${Math.round(brief.compensation.p25_salary).toLocaleString()}–${Math.round(brief.compensation.p75_salary).toLocaleString()}`
              : "No IQR"}
          </div>
        </div>
        <div className="rounded-xl border-[1.5px] border-[#191a23] bg-[#d0fae4]/60 p-3">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[#065f46]">Top Skill</div>
          <div className="mt-1 truncate text-lg font-bold text-[#171717]">
            {brief.top_skills[0]?.skill || "N/A"}
          </div>
          <div className="text-xs font-semibold text-[#065f46]">
            {brief.top_skills[0] ? `${brief.top_skills[0].share_pct.toFixed(1)}% of postings` : "No skills extracted"}
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div className="mt-5 flex gap-1.5 overflow-x-auto whitespace-nowrap border-b-[1.5px] border-[#e6e2ec] pb-2 text-xs font-bold">
        {(
          [
            ["insights", "Insights & Skills"],
            ["comp", "Pay & Employers"],
            ["postings", `Source Postings (${postings.length})`],
            ["audit", "Run Notes"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setActiveTab(key)}
            className={`rounded-xl border-[1.5px] px-3.5 py-1.5 transition ${
              activeTab === key
                ? "border-[#191a23] bg-[#8b5cf6] text-white shadow-[2px_2px_0_#191a23]"
                : "border-transparent text-[#525252] hover:bg-[#f3eefc] hover:text-[#171717]"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Tab Content */}
      <div className="mt-4">
        {activeTab === "insights" && (
          <div className="grid gap-5 lg:grid-cols-2">
            <div className="space-y-2.5">
              <div className="text-xs font-bold uppercase tracking-wider text-[#525252]">Key Insights</div>
              {brief.insights.map((ins, i) => (
                <div key={i} className="rounded-xl border-[1.5px] border-[#191a23] bg-white p-3">
                  <div className="flex items-center gap-2">
                    <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${confStyles(ins.confidence)}`}>
                      {ins.confidence} · {ins.evidence_count} postings
                    </span>
                    <span className="text-xs font-semibold text-[#8a8494]">{ins.dimension}</span>
                  </div>
                  <p className="mt-1.5 text-sm font-semibold text-[#171717]">{ins.claim}</p>
                  <p className="mt-0.5 text-xs text-[#525252]">{ins.rationale}</p>
                </div>
              ))}

              <div className="rounded-xl border-[1.5px] border-[#191a23] bg-[#f3eefc] p-3.5 text-xs text-[#171717]">
                <div className="font-bold text-[#6d28d9]">Campaign Recommendations</div>
                <div className="mt-1.5 space-y-1">
                  <div><span className="font-semibold text-[#525252]">Suggested Title:</span> {brief.recommendations.suggested_title}</div>
                  <div><span className="font-semibold text-[#525252]">Salary Band:</span> {brief.recommendations.salary_band}</div>
                  <div><span className="font-semibold text-[#525252]">Lead Skills:</span> {brief.recommendations.top_skills_to_lead.join(", ")}</div>
                  <div><span className="font-semibold text-[#525252]">JD Guidance:</span> {brief.recommendations.job_description_notes}</div>
                </div>
              </div>
            </div>

            <div>
              <div className="mb-1 text-xs font-bold uppercase tracking-wider text-[#525252]">
                Most-Requested Skills
              </div>
              <p className="mb-2.5 text-[11px] text-[#8a8494]">
                Counted once per posting from API description excerpts; skills listed only in full job pages may be undercounted.
              </p>
              {brief.top_skills.length > 0 ? (
                <div className="space-y-2.5 rounded-xl border-[1.5px] border-[#191a23] bg-white p-3.5">
                  {brief.top_skills.slice(0, 10).map((sk) => (
                    <div key={sk.skill}>
                      <div className="flex justify-between text-xs">
                        <span className="font-semibold text-[#171717]">{sk.skill}</span>
                        <span className="font-mono text-[#525252]">
                          {sk.posting_count} ({sk.share_pct.toFixed(1)}%)
                        </span>
                      </div>
                      <div className="mt-1 h-2.5 w-full overflow-hidden rounded-full border border-[#191a23]/20 bg-[#ebe5f5]">
                        <div
                          className="h-full rounded-full bg-[#8b5cf6]"
                          style={{ width: `${Math.max(6, (sk.posting_count / maxSkillCount) * 100)}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="rounded-xl border-[1.5px] border-[#191a23] bg-[#faf5fe] p-4 text-xs text-[#525252]">
                  No recurring skills extracted from this sample.
                </div>
              )}
            </div>
          </div>
        )}

        {activeTab === "comp" && (
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="rounded-xl border-[1.5px] border-[#191a23] bg-white p-4">
              <div className="mb-2 text-xs font-bold uppercase tracking-wider text-[#525252]">
                Annual Compensation ({brief.compensation.currency})
              </div>
              <div className="divide-y divide-[#e6e2ec] text-sm">
                {[
                  ["Minimum", brief.compensation.min_salary],
                  ["25th Percentile (P25)", brief.compensation.p25_salary],
                  ["Median (P50)", brief.compensation.median_salary],
                  ["75th Percentile (P75)", brief.compensation.p75_salary],
                  ["Maximum", brief.compensation.max_salary],
                ].map(([label, val]) => (
                  <div key={String(label)} className="flex justify-between py-2">
                    <span className="text-[#525252]">{label}</span>
                    <span className="font-mono font-bold text-[#171717]">
                      {formatMoney(val as number | null, brief.compensation.currency)}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-xl border-[1.5px] border-[#191a23] bg-white p-4">
              <div className="mb-2 text-xs font-bold uppercase tracking-wider text-[#525252]">
                Top Hiring Employers
              </div>
              {brief.demand.top_employers.length > 0 ? (
                <div className="divide-y divide-[#e6e2ec] text-sm">
                  {brief.demand.top_employers.slice(0, 8).map((emp) => (
                    <div key={emp.company} className="flex justify-between py-2">
                      <span className="font-medium text-[#171717]">{emp.company}</span>
                      <span className="rounded-full border border-[#191a23] bg-[#f3eefc] px-2.5 py-0.5 font-mono text-xs font-bold text-[#6d28d9]">
                        {emp.count}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-[#525252]">No employer breakdown available.</div>
              )}
            </div>
          </div>
        )}

        {activeTab === "postings" && !!brief.career_pages?.length && (
          <section className="mb-4 space-y-3 rounded-xl border border-violet-200 bg-violet-50 p-4 text-sm">
            <h3 className="font-bold">Career pages found with Exa</h3>
            <p>Ranked by matching terms. Check each opening before applying. These pages are excluded from market statistics.</p>
            {brief.career_pages.map(page => (
              <article key={page.url} className="rounded-lg bg-white p-3">
                <a className="font-semibold text-violet-800 underline" href={page.url} target="_blank" rel="noopener noreferrer">{page.title} ↗</a>
                <p className="my-1 text-xs text-violet-800">Matched {page.matches.join(" · ")}</p>
                <p className="break-words">{page.excerpt}</p>
                {page.company_url && <p className="my-2 break-words text-xs">
                  <a href={page.company_url} target="_blank" rel="noopener noreferrer" className="font-semibold underline">Company source ↗</a> {page.company_context}
                </p>}
                {page.related_url && <a className="text-xs underline" href={page.related_url} target="_blank" rel="noopener noreferrer">Compare possible job board match ↗</a>}
              </article>
            ))}
          </section>
        )}

        {activeTab === "postings" && (
          <div className="max-h-80 overflow-auto rounded-xl border-[1.5px] border-[#191a23] bg-white">
            <table className="w-full min-w-[580px] text-left text-xs">
              <thead className="sticky top-0 border-b-[1.5px] border-[#191a23] bg-[#f3eefc] text-[#171717]">
                <tr>
                  <th className="px-3 py-2.5 font-bold">Title</th>
                  <th className="px-3 py-2.5 font-bold">Company</th>
                  <th className="px-3 py-2.5 font-bold">Location</th>
                  <th className="px-3 py-2.5 font-bold">Disclosed Pay</th>
                  <th className="px-3 py-2.5 font-bold">Source</th>
                  <th className="px-3 py-2.5 font-bold">Link</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e6e2ec]">
                {postings.map((p) => (
                  <tr key={p.id} className="hover:bg-[#faf5fe]">
                    <td className="px-3 py-2 font-semibold text-[#171717]">{p.title}</td>
                    <td className="px-3 py-2 text-[#525252]">{p.company}</td>
                    <td className="px-3 py-2 text-[#525252]">{p.location}</td>
                    <td className="px-3 py-2 font-mono text-[#171717]">
                      {p.annual_salary_target && !p.salary_is_predicted
                        ? formatMoney(p.annual_salary_target, brief.compensation.currency)
                        : p.salary_is_predicted
                          ? "Predicted (excluded)"
                          : "—"}
                    </td>
                    <td className="px-3 py-2 text-[#525252]">{p.source}</td>
                    <td className="px-3 py-2">
                      {p.url ? (
                        <a
                          href={p.url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 font-semibold text-[#6d28d9] hover:underline"
                        >
                          Open <ExternalLink className="h-3 w-3" />
                        </a>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {activeTab === "audit" && (
          <div className="space-y-3 rounded-xl border-[1.5px] border-[#191a23] bg-[#faf5fe] p-4 text-xs text-[#171717]">
            <div className="flex flex-wrap gap-4">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-[#10b981]" />
                Raw fetched: <strong>{brief.run_notes.postings_fetched_raw}</strong>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Info className="h-3.5 w-3.5 text-[#6d28d9]" />
                Deduplicated & analysed: <strong>{brief.run_notes.postings_analysed}</strong>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <AlertTriangle className="h-3.5 w-3.5 text-[#d97706]" />
                Retries used: <strong>{brief.run_notes.retries_used}</strong>
              </span>
            </div>
            {brief.run_notes.questions_asked.length > 0 && (
              <div>
                <div className="font-bold text-[#171717]">Clarifying Q&A</div>
                {brief.run_notes.answers_given.length === 1 && brief.run_notes.questions_asked.length > 1 ? (
                  <div className="mt-1 space-y-1 text-[#525252]">
                    <ul className="list-disc space-y-1 pl-4">
                      {brief.run_notes.questions_asked.map((q, idx) => (
                        <li key={idx}>{q}</li>
                      ))}
                    </ul>
                    <div className="pt-1 font-medium text-[#171717]">
                      <span className="text-[#525252]">Reply:</span> {brief.run_notes.answers_given[0]}
                    </div>
                  </div>
                ) : (
                  <ul className="mt-1 list-disc space-y-1 pl-4 text-[#525252]">
                    {brief.run_notes.questions_asked.map((q, idx) => (
                      <li key={idx}>
                        {q} → <span className="font-semibold text-[#171717]">{brief.run_notes.answers_given[idx] || "(none)"}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
            {brief.run_notes.assumptions.length > 0 && (
              <div>
                <div className="font-bold text-[#171717]">Assumptions & Notes</div>
                <ul className="mt-1 list-disc space-y-1 pl-4 text-[#525252]">
                  {brief.run_notes.assumptions.map((a, idx) => (
                    <li key={idx}>{a}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
