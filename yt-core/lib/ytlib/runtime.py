"""Local runtime selection for model-backed tasks. Never probe accounts or retry elsewhere."""
from . import core

RUNTIMES = ("claude", "codex")
MODES = (*RUNTIMES, "both")
REVIEWS = ("off", "same", "cross")


def validate(mode, review):
    if mode not in MODES or review not in REVIEWS:
        raise ValueError("use yt runtime claude|codex|both [--review off|same|cross]")
    if review == "cross" and mode != "both":
        raise ValueError("cross review requires both runtimes; select --review same or off")
    return mode, review


def policy(path=None):
    config = core.read_json(path or core.CONFIG, {})
    data = config.get("runtimePolicy", {}) if isinstance(config, dict) else None
    if not isinstance(data, dict) or set(data) - {"mode", "review"}:
        raise ValueError("invalid runtimePolicy in config.json")
    return validate(data.get("mode", "both"), data.get("review", "off"))


def save(mode, review):
    validate(mode, review)
    with core.locked(core.CONFIG + ".lock"):
        config = core.read_json(core.CONFIG, {})
        if not isinstance(config, dict):
            raise ValueError("invalid config.json")
        config["runtimePolicy"] = {"mode": mode, "review": review}
        core.write_json_atomic(core.CONFIG, config)


def select(requested=None, review_of=None):
    mode, review = policy()
    if review_of is not None:
        if requested is not None:
            raise ValueError("--review-of selects the runtime; omit --runtime")
        if review == "off":
            raise ValueError("reviews are off; configure yt runtime first")
        source = core.load_sessions()["sessions"].get(review_of)
        if not source or source.get("runtime") not in RUNTIMES:
            raise ValueError(f"no registered runtime for task {review_of!r}")
        original = source["runtime"]
        requested = original if review == "same" else next(r for r in RUNTIMES if r != original)
    chosen = requested if requested is not None else ("claude" if mode == "both" else mode)
    if chosen not in RUNTIMES or mode not in ("both", chosen):
        raise ValueError(f"runtime {chosen!r} unavailable under yt runtime {mode}")
    return chosen
