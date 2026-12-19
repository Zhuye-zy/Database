"""Rebuild the reviewed presentation from the local slide master and figures."""
from pathlib import Path
import subprocess,sys
if __name__=='__main__':
    here=Path(__file__).resolve().parent
    subprocess.run(['node',str(here/'build_ppt.mjs')],check=True)
    subprocess.run([sys.executable,'-B',str(here.parents[1]/'check_results.py')],check=True)
