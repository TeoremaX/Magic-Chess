"""`python -m scripts.run_server` starts Raspberry/PC server with local .env."""
from scripts._env import load_local_env


def main():
    load_local_env()
    from server_python.main import main as run
    run()


if __name__ == "__main__":
    main()
