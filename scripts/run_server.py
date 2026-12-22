"""Start the server with shared settings plus local static-fork calibration."""
from pathlib import Path
from scripts._env import load_local_env


def main():
    load_local_env()
    calibration = Path(__file__).resolve().parents[1] / "calibracion_pinza.env"
    if calibration.is_file():
        load_local_env(str(calibration), override=True)
    from server_python.main import main as run
    run()


if __name__ == "__main__":
    main()
