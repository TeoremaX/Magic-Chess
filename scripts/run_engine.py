"""`python -m scripts.run_engine` starts optional PC engine with local .env."""
from scripts._env import load_local_env


def main():
    load_local_env()
    from engine_worker.main import main as run
    run()


if __name__ == "__main__":
    main()
