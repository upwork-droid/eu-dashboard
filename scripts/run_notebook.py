"""Runs a notebook's code cells in order in one namespace, without Jupyter (the settings come from the environment, e.g.
STAGE=build RUN_PLATFORMS=facebook ONLY_MEMBERS=<member_id>). Cells starting with % are skipped. Used by scripts/add_data.py.

  ~/miniconda3/envs/profile_analysis/bin/python scripts/run_notebook.py 5_member_analysis/preprocessing/Preprocess_All_Platforms.ipynb
"""
import json
import sys
import time

notebook = json.load(open(sys.argv[1], encoding="utf-8"))
namespace = {"__name__": "__main__"}
for i, cell in enumerate(notebook["cells"]):
    source = "".join(cell["source"])
    if cell["cell_type"] != "code" or source.lstrip().startswith("%"):
        continue
    start = time.time()
    print(f"----- cell {i}", flush=True)
    exec(compile(source, f"<cell {i}>", "exec"), namespace)
    print(f"----- cell {i} done in {time.time() - start:.0f}s", flush=True)
