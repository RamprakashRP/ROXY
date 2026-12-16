"""Interactive terminal CLI test harness for ROXY."""

from rich.console import Console
from rich.panel import Panel

from roxy.brain.engine import RoxyBrain
from roxy.brain.router import RouteTier
from roxy.config import get_settings

_HELP_TEXT = """Commands:
  /honorific <name>               Change how ROXY addresses you (default: Sir)
  /mode <conversational|concise>  Switch response length/style
  /flirt <off|subtle|playful>     Adjust ROXY's flirtation level
  /tier <auto|fast|reasoning>     Pin cloud tier or return to cost-optimized auto cascade
  /usage                          Show token usage, zero-cost offload %, and estimated savings
  /cache clear                    Clear the TTL response cache
  /status                         Show current ROXY configuration
  /clear                          Clear short-term conversation history
  /exit                           Quit CLI"""


def main() -> None:
    console = Console()
    settings = get_settings()
    brain = RoxyBrain(settings=settings, device_type="windows-laptop")
    forced_tier: RouteTier | None = None

    console.print(
        Panel.fit(
            f"[bold magenta]ROXY Core Brain (Module 2 — Cost-Optimized Cascade)[/bold magenta]\n"
            f"Tier 0 Local: [green]{settings.roxy_enable_local_tier0}[/green] | "
            f"Cache: [green]{settings.roxy_enable_response_cache}[/green] | "
            f"Fast: [cyan]{settings.roxy_fast_model}[/cyan] | "
            f"Reasoning: [cyan]{settings.roxy_reasoning_model}[/cyan]\n"
            f"Honorific: [green]{brain.persona.honorific}[/green] | "
            f"Type [yellow]/help[/yellow] for commands or [yellow]/exit[/yellow] to quit.",
            border_style="magenta",
        )
    )

    while True:
        try:
            user_input = console.input(f"\n[bold cyan]{brain.persona.honorific}> [/bold cyan]").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[magenta]ROXY:[/magenta] Anytime you need me, I'll be right here.")
            break

        if not user_input:
            continue

        if user_input.startswith("/"):
            parts = user_input.split(maxsplit=1)
            cmd = parts[0].lower()
            arg = parts[1].strip() if len(parts) > 1 else ""

            if cmd in {"/exit", "/quit"}:
                console.print(f"[magenta]ROXY:[/magenta] Always yours, {brain.persona.honorific}.")
                break
            if cmd == "/help":
                console.print(_HELP_TEXT)
                continue
            if cmd == "/clear":
                brain.clear_history()
                console.print("[dim]History cleared.[/dim]")
                continue
            if cmd == "/usage":
                s = brain.get_usage_summary()
                console.print(
                    f"[cyan]Usage ({s['day']}):[/cyan] turns={s['total_turns']} | "
                    f"local={s['local_hits']} | cache={s['cache_hits']} | "
                    f"fast={s['fast_calls']} | reasoning={s['reasoning_calls']} | "
                    f"zero_cost={s['zero_cost_pct']}% | "
                    f"tokens_used={s['total_tokens']}/{s['daily_token_budget']} | "
                    f"est_saved={s['estimated_tokens_saved']}"
                )
                continue
            if cmd == "/cache" and arg == "clear":
                brain.cache.clear()
                console.print("[dim]Response cache cleared.[/dim]")
                continue
            if cmd == "/status":
                console.print(
                    f"Honorific={brain.persona.honorific}, Mode={brain.persona.response_mode}, "
                    f"Flirt={brain.persona.flirt_level}, ForcedTier={forced_tier or 'auto'}, "
                    f"Tier0={settings.roxy_enable_local_tier0}, CacheEntries={len(brain.cache)}"
                )
                continue
            if cmd == "/honorific" and arg:
                brain.set_honorific(arg)
                console.print(f"[green]Honorific updated to '{brain.persona.honorific}'.[/green]")
                continue
            if cmd == "/mode" and arg in {"conversational", "concise"}:
                brain.set_response_mode(arg)  # type: ignore[arg-type]
                console.print(f"[green]Mode set to '{arg}'.[/green]")
                continue
            if cmd == "/flirt" and arg in {"off", "subtle", "playful"}:
                brain.set_flirt_level(arg)  # type: ignore[arg-type]
                console.print(f"[green]Flirt level set to '{arg}'.[/green]")
                continue
            if cmd == "/tier" and arg in {"auto", "fast", "reasoning"}:
                forced_tier = None if arg == "auto" else RouteTier(arg)
                console.print(f"[green]Routing tier set to '{arg}'.[/green]")
                continue

            console.print("[red]Unknown or invalid command. Type /help.[/red]")
            continue

        try:
            result = brain.process_turn(user_input, force_tier=forced_tier)
        except ValueError as exc:
            console.print(f"[yellow]{exc}[/yellow]")
            continue

        console.print(f"\n[bold magenta]ROXY:[/bold magenta] {result.reply_text}")
        status_note = f" | error={result.error}" if result.error else ""
        saved_note = (
            " (0 API credits!)"
            if result.route.tier in (RouteTier.LOCAL, RouteTier.CACHE)
            else ""
        )
        console.print(
            f"[dim]route={result.route.tier.value} ({result.route.model_name}) | "
            f"{result.total_latency_ms}ms | tokens={result.usage.total_tokens}{saved_note} | "
            f"reason={result.route.reason}{status_note}[/dim]"
        )


if __name__ == "__main__":
    main()
