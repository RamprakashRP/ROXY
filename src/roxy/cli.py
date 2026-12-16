"""Interactive terminal CLI test harness for ROXY Module 1."""

from rich.console import Console
from rich.panel import Panel

from roxy.brain.engine import RoxyBrain
from roxy.brain.router import RouteTier
from roxy.config import get_settings

_HELP_TEXT = """Commands:
  /honorific <name>        Change how ROXY addresses you (default: Sir)
  /mode <conversational|concise>  Switch response length/style
  /flirt <off|subtle|playful>     Adjust ROXY's flirtation level
  /tier <auto|fast|reasoning>     Pin model tier or return to hybrid auto-routing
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
            f"[bold magenta]ROXY Core Brain (Module 1 CLI)[/bold magenta]\n"
            f"Fast model: [cyan]{settings.roxy_fast_model}[/cyan] | "
            f"Reasoning model: [cyan]{settings.roxy_reasoning_model}[/cyan]\n"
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
            if cmd == "/status":
                console.print(
                    f"Honorific={brain.persona.honorific}, Mode={brain.persona.response_mode}, "
                    f"Flirt={brain.persona.flirt_level}, ForcedTier={forced_tier or 'auto'}"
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
        console.print(
            f"[dim]route={result.route.tier.value} ({result.route.model_name}) | "
            f"{result.total_latency_ms}ms | tokens={result.usage.total_tokens} | "
            f"reason={result.route.reason}{status_note}[/dim]"
        )


if __name__ == "__main__":
    main()
