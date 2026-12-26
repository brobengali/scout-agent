"use client";

import React, { useState } from "react";
import type { InterruptPayload } from "@/types/scout";

interface PlanReviewCardProps {
  plan: NonNullable<InterruptPayload["search_plan"]>;
  disabled: boolean;
  onSubmit: (payload: Record<string, unknown>) => void;
}

export function PlanReviewCard({ plan, disabled, onSubmit }: PlanReviewCardProps) {
  const [titles, setTitles] = useState(plan.title_variants.join(", "));
  const [location, setLocation] = useState(plan.location);
  const [dateDays, setDateDays] = useState(plan.date_days);
  const [target, setTarget] = useState(plan.target_postings);

  return (
    <div className="sj-card mt-3 rounded-2xl bg-[#faf5fe] p-4">
      <div className="text-xs font-bold uppercase tracking-wider text-[#6d28d9]">
        Review Search Plan
      </div>
      <p className="mt-2 text-xs text-neutral-600">
        If Exa is configured, submitting this plan also searches public career pages.
        Keep personal details out of the search fields.
      </p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <label className="text-xs font-semibold text-[#525252]">Title Variants</label>
          <input
            disabled={disabled}
            value={titles}
            onChange={(e) => setTitles(e.target.value)}
            className="mt-1 w-full rounded-xl border-[1.5px] border-[#191a23] bg-white px-3 py-2 text-sm text-[#171717] focus:outline-none focus:ring-2 focus:ring-[#8b5cf6] disabled:opacity-50"
          />
        </div>
        <div>
          <label className="text-xs font-semibold text-[#525252]">Location</label>
          <input
            disabled={disabled}
            value={location}
            onChange={(e) => setLocation(e.target.value)}
            className="mt-1 w-full rounded-xl border-[1.5px] border-[#191a23] bg-white px-3 py-2 text-sm text-[#171717] focus:outline-none focus:ring-2 focus:ring-[#8b5cf6] disabled:opacity-50"
          />
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="text-xs font-semibold text-[#525252]">Days</label>
            <input
              type="number"
              disabled={disabled}
              value={dateDays}
              onChange={(e) => setDateDays(Number(e.target.value))}
              className="mt-1 w-full rounded-xl border-[1.5px] border-[#191a23] bg-white px-3 py-2 text-sm text-[#171717] focus:outline-none focus:ring-2 focus:ring-[#8b5cf6] disabled:opacity-50"
            />
          </div>
          <div>
            <label className="text-xs font-semibold text-[#525252]">Target</label>
            <input
              type="number"
              disabled={disabled}
              value={target}
              onChange={(e) => setTarget(Number(e.target.value))}
              className="mt-1 w-full rounded-xl border-[1.5px] border-[#191a23] bg-white px-3 py-2 text-sm text-[#171717] focus:outline-none focus:ring-2 focus:ring-[#8b5cf6] disabled:opacity-50"
            />
          </div>
        </div>
      </div>

      {!disabled && (
        <div className="mt-4 flex flex-wrap gap-2">
          <button
            onClick={() => onSubmit({ approved: true })}
            className="sj-btn rounded-xl bg-[#8b5cf6] px-4 py-2 text-xs font-bold text-white hover:bg-[#6d28d9]"
          >
            Approve & Fetch
          </button>
          <button
            onClick={() =>
              onSubmit({
                approved: false,
                title_variants: titles,
                location,
                date_days: dateDays,
                target_postings: target,
              })
            }
            className="sj-btn rounded-xl bg-white px-4 py-2 text-xs font-bold text-[#171717] hover:bg-[#f3eefc]"
          >
            Save Edits & Fetch
          </button>
        </div>
      )}
    </div>
  );
}
