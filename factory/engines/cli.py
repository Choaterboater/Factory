"""Generic engine for any coding-agent CLI described by a harnesses.json entry:

    {"cmd": ["gemini", "--yolo", "-p", "{prompt}"], "model_flag": "--model", "default_model": null}

{prompt}, {dir} and {model} are substituted. Without a {prompt} placeholder the prompt goes over stdin."""
from .base import Engine


class CliEngine(Engine):
    spec: dict = {}

    def __init__(self, binary=None, extra_args=None, spec=None):
        self.spec = dict(spec or self.spec)
        cmd = self.spec.get("cmd") or [""]
        self.binary = cmd[0]
        self.default_model = self.spec.get("default_model", self.default_model)
        self.prompt_via_stdin = not any("{prompt}" in a for a in cmd[1:])
        super().__init__(binary, extra_args)

    def command(self, prompt, model, cwd):
        args = [a.replace("{prompt}", prompt).replace("{dir}", cwd).replace("{model}", model or "")
                for a in self.spec["cmd"][1:]]
        if model and self.spec.get("model_flag") and not any("{model}" in a for a in self.spec["cmd"]):
            args += [self.spec["model_flag"], model]
        return args

    def effort_args(self, effort):
        flag = self.spec.get("effort_flag")
        return [flag, effort] if flag else []


def make_cli_engine(name: str, spec: dict) -> type[CliEngine]:
    return type(f"CliEngine_{name.replace('-', '_')}", (CliEngine,), {"name": name, "spec": dict(spec)})
