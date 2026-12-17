"""Runs a browser script in Node, when Node is installed. The app itself never needs it."""
import json
import os
import shutil
import subprocess

STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
NODE = shutil.which("node")


def run(script: str, expression: str):
    with open(os.path.join(STATIC, script), encoding="utf-8") as handle:
        source = handle.read()
    code = source + "\nprocess.stdout.write(JSON.stringify(%s));" % expression
    done = subprocess.run([NODE, "-"], input=code, capture_output=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)
