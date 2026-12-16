"""Interactive terminal CLI test harness for ROXY."""

import asyncio
import ctypes
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from roxy.brain.engine import RoxyBrain
from roxy.brain.router import RouteTier
from roxy.config import get_settings
from roxy.voice.pipeline import VoicePipeline
from roxy.voice.tts import FAVORITE_VOICE_PRESETS, VOICE_PRESETS, EdgeTTSProvider, MockTTSProvider

_HELP_TEXT = """Commands:
  /honorific <name>               Change how ROXY addresses you (saved persistently)
  /mode <conversational|concise>  Switch response length/style (saved persistently)
  /flirt <off|subtle|playful>     Adjust ROXY's flirtation level (saved persistently)
  /tier <auto|fast|reasoning>     Pin cloud tier or return to cost-optimized auto cascade
  /device <type> [room]           Switch active device/room (e.g. /device s26-ultra bedroom)
  /voice presets                  List ROXY accents (Libby & Ava marked as favorites)
  /voice swap                     Toggle instantly between favorite voices (Libby <-> Ava)
  /voice accent <preset_id>       Switch & save ROXY's accent (e.g. british_playful, american_warm)
  /voice speak <text>             Speak text aloud in ROXY's current accent
  /voice audition [all|<preset>]  Generate & play ROXY voice samples to pick your favorite accent
  /tasks                          Show pending alarms, reminders, upcoming calendar & queued TV/call actions
  /deals                          Show your active price/deal watchlist
  /profile gemini-prompt          Print one-shot summary prompt for your current Gemini chat
  /profile import [file_path]     Import Gemini profile JSON (from file or interactive paste)
  /profile onboard                Interactive Q&A only for missing personal profile gaps
  /profile show                   Display your saved personal profile
  /profile set <sec> <key> <val>  Set a profile field (identity|schedule|preferences|extra_notes|private_local_notes)
  /profile export <file_path>     Save profile backup JSON locally
  /profile wipe                   Clear saved personal profile
  /memory list                    List stored long-term memories
  /memory recall <query>          Search long-term memories by semantic + keyword score
  /memory forget <id>             Delete a stored long-term memory by ID
  /usage                          Show token usage, zero-cost offload %, and estimated savings
  /cache clear                    Clear the TTL response cache
  /status                         Show current ROXY configuration & memory counts
  /clear                          Clear short-term conversation history (keeps long-term memories)
  /exit                           Quit CLI"""


def _handle_profile_command(console: Console, brain: RoxyBrain, arg: str) -> None:
    parts = arg.split(maxsplit=1)
    sub = parts[0].lower() if parts else "show"
    rest = parts[1].strip() if len(parts) > 1 else ""

    if sub == "gemini-prompt":
        console.print(
            Panel(
                brain.personal.get_gemini_export_prompt(),
                title="Copy-Paste Prompt for Current Gemini",
                border_style="cyan",
            )
        )
        return

    if sub == "import":
        raw_text = ""
        if rest:
            p = Path(rest)
            if p.exists() and p.is_file():
                raw_text = p.read_text(encoding="utf-8")
            else:
                raw_text = rest
        else:
            console.print(
                "[cyan]Paste Gemini's JSON response below, then type [bold]END[/bold] on a new line:[/cyan]"
            )
            lines: list[str] = []
            while True:
                line = console.input()
                if line.strip() == "END":
                    break
                lines.append(line)
            raw_text = "\n".join(lines)

        try:
            summary = brain.personal.import_from_text(raw_text)
        except (ValueError, TypeError) as exc:
            console.print(f"[red]Import failed:[/red] {exc}")
            return

        console.print(
            f"[green]Imported successfully![/green] Sections: {', '.join(summary.populated_sections) or 'none'} | "
            f"People={summary.people_count}, Goals={summary.goals_count}, Devices={summary.devices_count}"
        )
        if summary.remaining_gaps:
            console.print(
                f"[yellow]{len(summary.remaining_gaps)} remaining gaps.[/yellow] "
                "Run `/profile onboard` to fill only what Gemini didn't know."
            )
        return

    if sub == "onboard":
        gaps = brain.personal.get_missing_gaps()
        if not gaps:
            console.print(f"[green]Your personal profile is already well populated, {brain.persona.honorific}![/green]")
            return
        console.print(
            f"[magenta]ROXY:[/magenta] I only have {len(gaps)} quick questions Gemini didn't cover "
            "(press Enter to skip any):"
        )
        for gap in gaps:
            ans = console.input(f"[cyan]{gap['question']}[/cyan]\n> ").strip()
            if not ans:
                continue
            sec, field = gap["section"], gap["field"]
            if sec in {"identity", "schedule", "preferences"}:
                brain.personal.update_field(sec, field, ans)
            elif sec == "goals":
                for item in [x.strip() for x in ans.split(",") if x.strip()]:
                    brain.personal.add_goal(item)
            elif sec == "devices":
                brain.personal.update_field("extra_notes", "device_rooms", ans)
        console.print(f"[green]Updated! Thank you, {brain.persona.honorific}.[/green]")
        return

    if sub == "show":
        console.print(brain.personal.export_json())
        return

    if sub == "set":
        set_parts = rest.split(maxsplit=2)
        if len(set_parts) < 3:
            console.print("[red]Usage: /profile set <section> <key> <value>[/red]")
            return
        sec, key, val = set_parts
        try:
            brain.personal.update_field(sec, key, val)
            console.print(f"[green]Updated {sec}.{key}.[/green]")
        except ValueError as exc:
            console.print(f"[red]{exc}[/red]")
        return

    if sub == "export" and rest:
        out_path = Path(rest)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(brain.personal.export_json(), encoding="utf-8")
        console.print(f"[green]Exported personal profile to {out_path}.[/green]")
        return

    if sub == "wipe":
        brain.personal.wipe_profile()
        console.print("[yellow]Personal profile cleared.[/yellow]")
        return

    console.print("[red]Unknown /profile subcommand. Type /help.[/red]")


def _play_mp3_file(path: Path) -> bool:
    """Play an MP3 file natively on Windows without launching external player windows."""
    if sys.platform != "win32":
        return False
    try:
        winmm = ctypes.windll.winmm  # type: ignore[attr-defined]
        alias = "roxy_audition"
        winmm.mciSendStringW(f"close {alias}", None, 0, 0)
        err = winmm.mciSendStringW(
            f'open "{path.resolve()}" type mpegvideo alias {alias}', None, 0, 0
        )
        if err != 0:
            return False
        winmm.mciSendStringW(f"play {alias} wait", None, 0, 0)
        winmm.mciSendStringW(f"close {alias}", None, 0, 0)
        return True
    except Exception:  # noqa: BLE001
        return False


def _handle_voice_command(
    console: Console,
    brain: RoxyBrain,
    voice_pipeline: VoicePipeline,
    arg: str,
) -> None:
    parts = arg.split(maxsplit=1)
    sub = parts[0].lower() if parts else "presets"
    rest = parts[1].strip() if len(parts) > 1 else ""

    if sub == "presets":
        for pid, p in VOICE_PRESETS.items():
            marker = "[green]*[/green]" if pid == voice_pipeline.default_preset_id else " "
            fav = " [yellow](favorite)[/yellow]" if pid in FAVORITE_VOICE_PRESETS else ""
            console.print(f"{marker} [cyan]{pid}[/cyan]{fav} — {p.label}: {p.description}")
        return

    if sub == "swap":
        next_id = (
            FAVORITE_VOICE_PRESETS[1]
            if voice_pipeline.default_preset_id == FAVORITE_VOICE_PRESETS[0]
            else FAVORITE_VOICE_PRESETS[0]
        )
        preset = voice_pipeline.set_default_preset(next_id)
        brain.memory.save_preference("voice_preset", preset.preset_id, category="voice")
        console.print(f"[green]Swapped voice to:[/green] {preset.label} ({preset.preset_id})")
        return

    if sub == "accent" and rest:
        try:
            preset = voice_pipeline.set_default_preset(rest)
        except ValueError as exc:
            console.print(f"[red]{exc}[/red]")
            return
        brain.memory.save_preference("voice_preset", preset.preset_id, category="voice")
        console.print(f"[green]Active voice saved:[/green] {preset.label} ({preset.preset_id})")
        return

    if sub == "speak" and rest:
        out_dir = Path("data/voice_audition")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "speak.mp3"
        audio, cached = asyncio.run(voice_pipeline.synthesize_text(rest))
        out_path.write_bytes(audio)
        played = _play_mp3_file(out_path)
        console.print(
            f"[dim]Spoke with {voice_pipeline.default_preset_id} "
            f"(cached={cached}, played={played}, saved={out_path})[/dim]"
        )
        return

    if sub == "audition":
        targets = (
            list(VOICE_PRESETS.keys())
            if not rest or rest.lower() == "all"
            else [rest.lower()]
        )
        out_dir = Path("data/voice_audition")
        out_dir.mkdir(parents=True, exist_ok=True)
        sample_line = (
            f"Hey {brain.persona.honorific}, I'm Roxy. Always yours, always ready—just say the word."
        )
        for pid in targets:
            if pid not in VOICE_PRESETS:
                console.print(f"[red]Unknown preset '{pid}'.[/red]")
                continue
            preset = VOICE_PRESETS[pid]
            console.print(f"\n[magenta]Auditioning {pid}[/magenta] ({preset.label})...")
            audio, _ = asyncio.run(voice_pipeline.synthesize_text(sample_line, preset_id=pid))
            clip_path = out_dir / f"{pid}.mp3"
            clip_path.write_bytes(audio)
            played = _play_mp3_file(clip_path)
            console.print(f"[dim]Saved {clip_path} ({len(audio)} bytes, played={played})[/dim]")
        return

    console.print("[red]Usage: /voice <presets|accent <id>|speak <text>|audition [all|<id>]>[/red]")


def main() -> None:
    console = Console()
    settings = get_settings()
    brain = RoxyBrain(settings=settings, device_type="windows-laptop")
    saved_voice = brain.memory.load_preference("voice_preset")
    initial_preset = (
        str(saved_voice)
        if isinstance(saved_voice, str) and saved_voice in VOICE_PRESETS
        else settings.roxy_voice_preset
    )
    tts_provider = MockTTSProvider() if settings.roxy_tts_provider == "mock" else EdgeTTSProvider()
    voice_pipeline = VoicePipeline(tts_provider, default_preset_id=initial_preset)
    forced_tier: RouteTier | None = None
    gaps_count = len(brain.personal.get_missing_gaps())

    console.print(
        Panel.fit(
            f"[bold magenta]ROXY Core Brain (Module 6 — Voice, Personalization & Memory)[/bold magenta]\n"
            f"DB: [green]{settings.roxy_memory_db_path}[/green] | "
            f"Honorific: [green]{brain.persona.honorific}[/green] | "
            f"Voice: [cyan]{voice_pipeline.default_preset_id}[/cyan] | "
            f"Device: [cyan]{brain.context.device_type}[/cyan] | "
            f"Profile Gaps: [yellow]{gaps_count}[/yellow]\n"
            f"Tip: Run [yellow]/voice audition[/yellow] to compare accents, or [yellow]/help[/yellow].",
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
            if cmd == "/profile":
                _handle_profile_command(console, brain, arg)
                continue
            if cmd == "/voice":
                _handle_voice_command(console, brain, voice_pipeline, arg)
                continue
            if cmd == "/tasks":
                rems = brain.tasks.list_reminders(status="pending", limit=15)
                evts = brain.tasks.list_upcoming_events(limit=10)
                console.print(f"[cyan]Pending Alarms/Reminders ({len(rems)}):[/cyan]")
                for r in rems:
                    console.print(f"• {r.id} [{r.kind}] {r.title} @ {r.trigger_at}")
                console.print(f"[cyan]Upcoming Calendar ({len(evts)}):[/cyan]")
                for e in evts:
                    console.print(f"• {e.id} {e.title} @ {e.start_at}")
                continue
            if cmd == "/deals":
                watches = brain.tasks.list_deal_watches(limit=20)
                if not watches:
                    console.print("[dim]No deal watches saved yet.[/dim]")
                for w in watches:
                    cap = f" <= {w.max_price} {w.currency}" if w.max_price else ""
                    console.print(f"• [cyan]{w.id}[/cyan] [{w.category}] {w.item_name}{cap}")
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
                    f"ProfileGaps={len(brain.personal.get_missing_gaps())}, "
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
