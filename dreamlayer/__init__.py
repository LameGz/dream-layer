"""Dream Layer — event-driven recall for personal agents."""

__version__ = "0.2.0"


def register(ctx):
    """Hermes plugin entry point. Keep all host imports out of the standalone CLI."""
    from functools import partial

    from .hermes import on_turn
    from .hermes_cli import configure, handle

    ctx.register_hook("pre_llm_call", partial(on_turn, ctx))
    ctx.register_cli_command(name="dreamlayer", help="Review and import private memories",
                             setup_fn=configure, handler_fn=partial(handle, ctx))
