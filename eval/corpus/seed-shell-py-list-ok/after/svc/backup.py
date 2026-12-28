import subprocess


def backup(name):
    subprocess.run(["tar", "czf", f"/tmp/{name}.tgz", f"data/{name}"], check=True)
