import concurrent.futures
import logging
import math
import os
import socket
import time

import requests
from flask import Flask, jsonify, request

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)


def calculate_primes_for_duration(duration_seconds: float) -> tuple[int, float]:
    """Perform CPU-intensive prime number counting for the given duration."""
    start = time.monotonic()
    deadline = start + duration_seconds
    prime_count = 0
    candidate = 2

    while time.monotonic() < deadline:
        limit = int(math.isqrt(candidate))
        is_prime = True
        for divisor in range(2, limit + 1):
            if candidate % divisor == 0:
                is_prime = False
                break
        if is_prime:
            prime_count += 1
        candidate += 1

    elapsed = time.monotonic() - start
    return prime_count, elapsed


@app.route("/api/message", methods=["GET"])
def get_message():
    return jsonify(
        {
            "message": "Hello from Python v2.0!",
            "application": "Kubernetes homework",
        }
    )


@app.route("/api/info", methods=["GET"])
def get_info():
    return jsonify(
        {
            "hostname": socket.gethostname(),
            "version": os.getenv("APP_VERSION", "2.0"),
        }
    )


@app.route("/api/compute", methods=["GET"])
def compute():
    raw_seconds = request.args.get("seconds", "5")
    try:
        seconds = float(raw_seconds)
    except ValueError:
        seconds = 5.0
    seconds = max(0.1, min(seconds, 15.0))

    result, elapsed = calculate_primes_for_duration(seconds)
    return jsonify(
        {
            "hostname": socket.gethostname(),
            "execution_time": round(elapsed, 2),
            "calculation": "prime numbers",
            "result": result,
        }
    )


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


def send_compute_request(backend_url: str, compute_duration: float) -> None:
    """Send a single compute request to the backend service and log the result."""
    url = f"{backend_url.rstrip('/')}/api/compute"
    try:
        response = requests.get(
            url,
            params={"seconds": compute_duration},
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        logger.info(
            "Request succeeded: status=%s hostname=%s execution_time=%s result=%s",
            response.status_code,
            data.get("hostname"),
            data.get("execution_time"),
            data.get("result"),
        )
    except requests.RequestException as exc:
        logger.error("Request to %s failed: %s", url, exc)


def run_load_generator() -> None:
    """Continuously send concurrent batches of compute requests to the backend."""
    backend_url = os.getenv("BACKEND_URL", "http://python-backend:5050")
    request_interval = float(os.getenv("REQUEST_INTERVAL", "1"))
    compute_duration = float(os.getenv("COMPUTE_DURATION", "5"))
    concurrent_requests = int(os.getenv("CONCURRENT_REQUESTS", "3"))

    logger.info(
        "Starting load-generator mode: BACKEND_URL=%s REQUEST_INTERVAL=%ss "
        "COMPUTE_DURATION=%ss CONCURRENT_REQUESTS=%d",
        backend_url,
        request_interval,
        compute_duration,
        concurrent_requests,
    )

    with concurrent.futures.ThreadPoolExecutor(
        max_workers=max(1, concurrent_requests)
    ) as executor:
        while True:
            futures = [
                executor.submit(send_compute_request, backend_url, compute_duration)
                for _ in range(concurrent_requests)
            ]
            concurrent.futures.wait(futures)
            time.sleep(max(0.0, request_interval))


if __name__ == "__main__":
    app_mode = os.getenv("APP_MODE", "server").strip().lower()
    if app_mode == "load-generator":
        run_load_generator()
    elif app_mode == "server":
        logger.info("Starting server mode on port 5000")
        app.run(host="0.0.0.0", port=5000, threaded=True)
    else:
        raise ValueError(f"Unsupported APP_MODE: {app_mode}")
