"""Interactive terminal CLI test harness for ROXY."""

from rich.console import Console
from rich.panel import Panel

from roxy.brain.engine import RoxyBrain
from roxy.brain.router import RouteTier
from roxy.config import get_settings

_HELP_TEXT = """Commands:
  /honorific <name>               Change how ROXY addresses you (saved persistently)
  /mode <conversational|concise>  Switch response length/style (saved persistently)
  /flirt <off|subtle|playful>     Adjust ROXY's flirtation level (saved persistently)
  /tier <auto|fast|reasoning>     Pin cloud tier or return to cost-optimized auto cascade
  /device <type> [room]           Switch active device/room (e.g. /device s26-ultra bedroom)
  /memory list                    List stored long-term memories
  /memory recall <query>          Search long-term memories by semantic + keyword score
  /memory forget <id>             Delete a stored long-term memory by ID
  /usage                          Show token usage, zero-cost offload %, and estimated savings
  /cache clear                    Clear the TTL response cache
  /status                         Show current ROXY configuration & memory counts
  /clear                          Clear short-term conversation history (keeps long-term memories)
  /exit                           Quit CLI"""


def main() -> None:
    console = Console()
    settings = get_settings()
    brain = RoxyBrain(settings=settings, device_type="windows-laptop")
    forced_tier: RouteTier | None = None

    console.print(
        Panel.fit(
            f"[bold magenta]ROXY Core Brain (Module 3 — Unified Memory & Cost Cascade)[/bold magenta]\n"
            f"DB: [green]{settings.roxy_memory_db_path}[/green] | "
            f"Session: [cyan]{brain.session_id}[/cyan] | "
            f"Loaded Turns: [cyan]{len(brain.history)}[/cyan] | "
            f"Memories: [cyan]{len(brain.memory.list_memories())}[/cyan]\n"
            f"Honorific: [green]{brain.persona.honorific}[/green] | "
            f"Device: [cyan]{brain.context.device_type}[/cyan] | "
            f"Type [yellow]/help[/yellow] or [yellow]/exit[/yellow].",
            border_style="magenta",
        )
    )

    while True:
        try:
            user_input = console.input(
                f"\n[bold cyan]{brain.persona.honorific} ({brain.context.device_type})> [/bold cyan]"
            ).strip()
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
                console.print("[dim]Short-term history cleared (long-term memories preserved).[/dim]")
                continue
            if cmd == "/device" and arg:
                d_parts = arg.split(maxsplit=1)
                dev_type = d_parts[0]
                room = d_parts[1] if len(d_parts) > 1 else None
                brain.switch_device(dev_type, room=room)
                console.print(
                    f"[green]Active device switched to '{brain.context.device_type}'"
                    + (f" in '{brain.context.room}'" if brain.context.room else "")
                    + ".[/green]"
                )
                continue
            if cmd == "/memory":
                m_parts = arg.split(maxsplit=1)
                sub = m_parts[0].lower() if m_parts else "list"
                m_arg = m_parts[1].strip() if len(m_parts) > 1 else ""
                if sub == "list":
                    items = brain.memory.list_memories(limit=20)
                    if not items:
                        console.print("[dim]No long-term memories stored yet.[/dim]")
                    for m in items:
                        console.print(f"• [cyan]{m.id}[/cyan] [{m.kind}] {m.content} (imp={m.importance})")
                    continue
                if sub == "recall" and m_arg:
                    matches = brain.memory.recall(m_arg, limit=5)
                    if not matches:
                        console.print("[dim]No matching memories found.[/dim]")
                    for match in matches:
                        console.print(
                            f"• [cyan]{match.record.id}[/cyan] (score={match.score}) {match.record.content}"
                        )
                    continue
                if sub == "forget" and m_arg:
                    removed = brain.memory.forget_memory(m_arg)
                    console.print(
                        f"[green]Deleted {m_arg}.[/green]"
                        if removed
                        else f"[yellow]Memory '{m_arg}' not found.[/yellow]"
                    )
                    continue
                console.print("[red]Usage: /memory <list|recall <query>|forget <id>>[/red]")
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
                    f"Flirt={brain.persona.flirt_level}, Device={brain.context.device_type}, "
                    f"Room={brain.context.room}, Memories={len(brain.memory.list_memories())}, "
                    f"ForcedTier={forced_tier or 'auto'}, CacheEntries={len(brain.cache)}"
                )
                continue
            if cmd == "/honorific" and arg:
                brain.set_honorific(arg)
                console.print(f"[green]Honorific updated & saved: '{brain.persona.honorific}'.[/green]")
                continue
            if cmd == "/mode" and arg in {"conversational", "concise"}:
                brain.set_response_mode(arg)  # type: ignore[arg-type]
                console.print(f"[green]Mode saved: '{arg}'.[/green]")
                continue
            if cmd == "/flirt" and arg in {"off", "subtle", "playful"}:
                brain.set_flirt_level(arg)  # type: ignore[arg-type]
                console.print(f"[green]Flirt level saved: '{arg}'.[/green]")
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
        mem_note = (
            f" | memories={len(result.recalled_memories)}"
            if result.recalled_memories
            else ""
        )
        saved_note = (
            " (0 API credits!)"
            if result.route.tier in (RouteTier.LOCAL, RouteTier.CACHE)
            else ""
        )
        console.print(
            f"[dim]route={result.route.tier.value} ({result.route.model_name}) | "
            f"{result.total_latency_ms}ms | tokens={result.usage.total_tokens}{saved_note}{mem_note} | "
            f"reason={result.route.reason}{status_note}[/dim]"
        )


if __name__ == "__main__":
    main()
