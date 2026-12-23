"""Starts Time 'Til Impact from this folder. Everything it writes stays in the `data` folder here."""
import os
import runpy
import sys

here = os.path.dirname(os.path.abspath(__file__))
os.environ["TIME_TIL_IMPACT_INSTALL_DIR"] = here
os.environ["TIME_TIL_IMPACT_DATA_DIR"] = os.path.join(here, "data")
sys.path.insert(0, os.path.join(here, "app"))
sys.argv[0] = "time_til_impact"
runpy.run_module("time_til_impact", run_name="__main__", alter_sys=True)
