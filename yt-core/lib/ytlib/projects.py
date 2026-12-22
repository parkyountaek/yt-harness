"""Local project preferences, trusted check suggestions and configuration diagnostics."""
import json
import os
from pathlib import Path

from . import core, efficiency, gitwork, launch, runtime

PROFILES = os.path.join(core.LOCAL, "projects.json")
ROUTES = os.path.join(core.LOCAL, "routes.json")
CHOICES = {"efficiency": tuple(efficiency.LIMITS), "modules": ("suggest", "auto", "off")}
CHECKS = {
    "python": (("pyproject.toml", "requirements.txt", "setup.py"), "Run the documented Python tests and lint checks."),
    "node": (("package.json",), "Check the package's test and lint scripts."),
    "typescript": (("tsconfig.json",), "Verify type checking with the project's TypeScript configuration."),
    "gradle": (("build.gradle", "build.gradle.kts"), "Check the affected Gradle modules."),
    "maven": (("pom.xml",), "Run the relevant Maven tests."),
    "go": (("go.mod",), "Run tests for the affected Go packages."),
    "rust": (("Cargo.toml",), "Run Rust tests for the affected crates."),
    "container": (("Dockerfile",), "Review container build inputs and stages."),
    "ci": ((".github/workflows",), "Check workflow syntax and triggers."),
    "harness": (("yt-core/plugin.yaml", "harness.yaml"), "Check generated plugins and runtime contracts."),
}


def read(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate key {key!r}")
            result[key] = value
        return result

    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f, object_pairs_hook=unique)
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data
    except FileNotFoundError:
        return {}
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc


def root(name=None):
    if name is None:
        return launch.workspace()
    config = read(core.CONFIG)
    if any(not isinstance(p, str) or not p for p in mapping(config, "repos").values()):
        raise ValueError("invalid repository paths. Run yt config check")
    repos = gitwork.repos()
    if name not in repos:
        raise ValueError(f"unknown repo {name!r}, choose from {', '.join(sorted(repos))}")
    return repos[name]


def detect(path):
    found = {}
    for name, (markers, _) in CHECKS.items():
        for marker in markers:
            if (Path(path) / marker).exists():
                found[name] = marker
                break
    return found


def validate(profile):
    if not isinstance(profile, dict):
        raise ValueError("expected a project settings object")
    for key, value in profile.items():
        if key not in CHOICES or value not in CHOICES[key]:
            raise ValueError(f"invalid {key!r}. Use yt project setup")


def resolve(path, override=None):
    profile = read(PROFILES).get(path, {})
    validate(profile)
    return efficiency.mode(override if override is not None else profile.get("efficiency")), profile.get("modules", "suggest")


def guidance(path, mode):
    if mode != "auto":
        return ""
    found = detect(path)
    if not found:
        return ""
    return "\n\n## Project checks\n\nFollow repository rules. Apply relevant checks to this change.\n" + "\n".join(
        f"- {CHECKS[name][1]}" for name in found)


def configure(path, args):
    if args == ["setup"]:
        print(f"Project settings for {path}")
        print("Enter keeps the current choice. Type inherit to remove an override.")
        print("1. Test output size. Required checks and access stay unchanged.")
        print("   economy = short (1 KiB), balanced = normal (3 KiB), quality = detailed (8 KiB)")
        print("2. Check suggestions. No commands run automatically.")
        print("   suggest = preview, auto = add to repository tasks, off = disable")
        before = read(PROFILES).get(path, {})
        if not isinstance(before, dict):
            raise ValueError("invalid profile. Run yt project reset")
        updates = {}
        for key, values in CHOICES.items():
            current = before.get(key, "inherit")
            default = efficiency.mode() if key == "efficiency" else "suggest"
            while True:
                value = input(f"{key} [{current}, inherited: {default}]: ").strip().lower()
                if value in ("", "inherit", *values):
                    break
                print("Choose " + ", ".join((*values, "inherit")))
            if value and value != current:
                updates[key] = value
                print(f"  {key}: {current} -> {value}")
        if not updates or input("Save these changes? [y/N] ").strip().lower() not in ("y", "yes"):
            print("No changes.")
            return
    elif args == ["reset"]:
        updates = None
    elif len(args) == 3 and args[0] == "set" and args[1] in CHOICES:
        updates = {args[1]: args[2]}
    else:
        raise ValueError("use yt project [setup|reset|set efficiency|modules VALUE]")
    if updates is not None and not os.path.isdir(path):
        raise ValueError("project folder does not exist")
    with core.locked(PROFILES + ".lock"):
        profiles = read(PROFILES)
        previous = profiles.pop(path, {})
        profile = previous if updates is not None else {}
        if not isinstance(profile, dict):
            raise ValueError("invalid profile. Run yt project reset")
        for key, value in (updates or {}).items():
            if value == "inherit":
                profile.pop(key, None)
            else:
                profile[key] = value
        validate(profile)
        if profile:
            profiles[path] = profile
        core.write_json_atomic(PROFILES, profiles)
    print(f"Saved project preferences for {path}.")


def mapping(data, key):
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise ValueError(f"{key} must be an object")
    return value


def problems(current=None):
    issues = []
    for path in (core.CONFIG, ROUTES, PROFILES):
        try:
            read(path)
        except (OSError, ValueError) as exc:
            issues.append(str(exc))
    if issues:
        return issues
    try:
        config = read(core.CONFIG)
        for setting in (runtime.policy, efficiency.mode):
            try:
                setting()
            except ValueError as exc:
                issues.append(str(exc))
        profiles = read(PROFILES)
        names = set(core.harness_names())
        checkout = os.path.realpath(core.REPO)
        seen = {checkout: gitwork.SELF}
        repo_names = {gitwork.SELF}
        for name, raw in mapping(config, "repos").items():
            if not isinstance(raw, str) or not raw:
                issues.append(f"repos.{name}: expected a path")
                continue
            path = os.path.realpath(os.path.expanduser(raw))
            if name == gitwork.SELF:
                if path != checkout:
                    issues.append(f"{name} is reserved for this checkout")
                continue
            repo_names.add(name)
            if path in seen:
                issues.append(f"duplicate repository: {name} and {seen[path]}")
            seen[path] = name
            if not os.path.isdir(os.path.join(path, ".git")):
                issues.append(f"repos.{name}: missing repository")
        routes = read(ROUTES).get("routes", [])
        if not isinstance(routes, list):
            raise ValueError("routes must be a list")
        kinds = set()
        for row in routes:
            if not isinstance(row, dict) or not isinstance(row.get("taskKind"), str) or not row["taskKind"].strip():
                issues.append("route missing taskKind")
                continue
            kind, harness = row["taskKind"], row.get("harness")
            if kind in kinds:
                issues.append(f"duplicate route: {kind}")
            kinds.add(kind)
            if not isinstance(harness, str) or harness not in names:
                issues.append(f"{kind}: unknown harness")
                continue
            expected = core.load_harness(harness)["folderKind"]
            if row.get("folderKind", expected) != expected:
                issues.append(f"{kind}: expected folderKind {expected}")
            if row.get("repo") and (expected not in ("repo", "worktree") or row["repo"] not in repo_names):
                issues.append(f"{kind}: incompatible or unknown repository")
        models = mapping(config, "models")
        for path in sorted(set(profiles) | set(models)):
            if current and path != current:
                continue
            if not os.path.isdir(path):
                issues.append(f"missing workspace: {path}" + (" (yt project reset --path PATH)" if path in profiles else ""))
            try:
                validate(profiles.get(path, {}))
                for harness, choices in mapping(models, path).items():
                    if harness not in names or not isinstance(choices, dict):
                        raise ValueError(f"unknown harness or invalid settings for {harness}")
                    for rt, choice in choices.items():
                        if rt not in runtime.RUNTIMES or not isinstance(choice, dict) or not isinstance(choice.get("model"), str) or not choice["model"]:
                            raise ValueError(f"invalid model choice for {harness}/{rt}")
                        launch.check_model(choice["model"], choice.get("effort"), rt)
            except ValueError as exc:
                issues.append(f"{path}: {exc}")
    except (OSError, ValueError) as exc:
        issues.append(str(exc))
    return issues


def describe(path):
    config = read(core.CONFIG)
    profile = read(PROFILES).get(path, {})
    mode, modules = resolve(path)
    allowed, review = runtime.policy()
    source = "project" if "efficiency" in profile else "global" if "efficiency" in config else "default"
    found = detect(path) if modules != "off" else {}
    budgets = efficiency.LIMITS[mode]
    lines = [f"Project: {path}", f"Runtime: {allowed} | separate review: {review} (machine)",
             f"Efficiency: {mode} ({source}, {budgets} excerpt bytes)",
             f"Modules: {modules} ({'project' if 'modules' in profile else 'default'})"]
    for harness, choices in mapping(mapping(config, "models"), launch.workspace()).items():
        if isinstance(choices, dict):
            for rt, choice in choices.items():
                if isinstance(choice, dict):
                    lines.append(f"  {harness} on {rt}: {choice.get('model')} ({choice.get('effort', 'default')})")
    lines.extend(f"  {name} ({marker})  {CHECKS[name][1]}" for name, marker in found.items())
    if not found and modules != "off":
        lines.append("  No recognized project markers.")
    lines += ["Model defaults use the launch workspace. Explicit flags override preferences within runtime limits.",
              "Auto adds check guidance to repository tasks only. It never runs scripts by itself.",
              "yt project setup  |  yt config check  |  yt history --current  |  yt panel --current"]
    return "\n".join(lines)
