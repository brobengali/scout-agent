"""Interactive CLI runner for the Talent Market Scout Agent with multi-stage HITL & Store memory."""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path

from langgraph.types import Command
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from talent_scout.graph import create_scout_app

console = Console()


def run_cli(
    query: str,
    out_dir: str | None = None,
    user_id: str = "cli_user",
    review_plan: bool = False,
) -> None:
    """Run the Talent Market Scout Agent end-to-end in the terminal."""
    app = create_scout_app()
    thread_id = f"cli-{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id, "user_id": user_id}}

    console.print(Panel(f"[bold cyan]Talent Market Scout[/bold cyan]\nRequest: {query}", expand=False))

    with console.status("[bold green]Assessing hiring request..."):
        result = app.invoke(
            {"raw_query": query, "require_plan_approval": review_plan},
            config=config,
        )

    questions_record: dict = {"questions": [], "answers": []}

    # Handle HITL interrupt() pauses (Step 2 clarification and Step 3 search plan approval)
    while "__interrupt__" in result and result["__interrupt__"]:
        interrupt_info = result["__interrupt__"][0].value
        itype = interrupt_info.get("type", "clarification_needed")

        if itype == "clarification_needed":
            questions = interrupt_info.get("questions", [])
            reasoning = interrupt_info.get("reasoning", "")
            console.print(
                Panel(f"[bold yellow]Clarification Needed[/bold yellow]\n{reasoning}", expand=False)
            )
            answers: list[str] = []
            for idx, q in enumerate(questions, start=1):
                ans = console.input(f"[bold]Q{idx}. {q}[/bold]\n> ").strip()
                answers.append(ans)

            questions_record = {"questions": questions, "answers": answers}
            with console.status("[bold green]Resuming & drafting search plan..."):
                result = app.invoke(Command(resume={"answers": answers}), config=config)

        elif itype == "plan_approval":
            plan = interrupt_info.get("search_plan", {})
            console.print(
                Panel(
                    f"[bold cyan]Search Plan Review[/bold cyan]\n"
                    f"Titles: {', '.join(plan.get('title_variants', []))}\n"
                    f"Location: {plan.get('location')} ({plan.get('country_code')}) | "
                    f"Window: {plan.get('date_days')}d | Target: {plan.get('target_postings')}",
                    expand=False,
                )
            )
            console.print("If configured, Exa will also search public career pages using this plan.")
            choice = console.input("[bold]Approve plan? (Enter=yes, 'e'=edit): [/bold]").strip().lower()
            if choice not in {"", "y", "yes", "e"}:
                console.print("Search cancelled.")
                return
            if choice == "e":
                new_titles = console.input("Title variants (comma-separated, blank to keep): ").strip()
                new_loc = console.input("Location (blank to keep): ").strip()
                new_days = console.input("Date window in days (blank to keep): ").strip()
                resume_data: dict = {"approved": False}
                if new_titles:
                    resume_data["title_variants"] = new_titles
                if new_loc:
                    resume_data["location"] = new_loc
                if new_days.isdigit():
                    resume_data["date_days"] = int(new_days)
            else:
                resume_data = {"approved": True}

            with console.status("[bold green]Fetching postings & analysing market..."):
                result = app.invoke(Command(resume=resume_data), config=config)
        else:
            break

    brief = result.get("brief")
    brief_md = result.get("brief_markdown", "")

    if not brief:
        console.print("[bold red]No market brief was produced.[/bold red]")
        return

    console.print("\n")
    console.print(Markdown(brief_md))

    if out_dir:
        out_path = Path(out_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        (out_path / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf-8")
        (out_path / "brief.md").write_text(brief_md, encoding="utf-8")
        (out_path / "questions.json").write_text(
            json.dumps(questions_record, indent=2), encoding="utf-8"
        )
        console.print(f"\n[green]Saved outputs to {out_path.resolve()}[/green]")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Talent Market Scout Agent.")
    parser.add_argument("query", nargs="?", help="Hiring request, e.g. 'Data Analyst, Bangalore'")
    parser.add_argument("--out-dir", "-o", default=None, help="Directory to save brief.json and brief.md")
    parser.add_argument("--user-id", default="cli_user", help="User ID for LangGraph Store preferences")
    parser.add_argument("--review-plan", action="store_true", help="Pause to approve/edit search plan before fetching")
    args = parser.parse_args()

    query = args.query or console.input("[bold]Enter hiring request (role & location): [/bold]").strip()
    if not query:
        console.print("[red]Error: hiring request cannot be empty.[/red]")
        raise SystemExit(1)

    run_cli(query, out_dir=args.out_dir, user_id=args.user_id, review_plan=args.review_plan)


if __name__ == "__main__":
    main()
