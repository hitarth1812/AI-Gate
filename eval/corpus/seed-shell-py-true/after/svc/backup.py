import subprocess


def backup(name):
    subprocess.run(f"tar czf /tmp/{name}.tgz data/{name}", shell=True, check=True)
