# Template sources contain unrendered {{placeholders}}; their tests only run inside
# scaffolded projects (see `python factory_templates.py verify`), never from the repo root.
collect_ignore_glob = ["*"]
