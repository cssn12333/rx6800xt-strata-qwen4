"""Benchmark the optional Heretic model on loopback only, without a LAN listener."""
import start

if __name__ == '__main__':
    raise SystemExit(start.main(runner=lambda key: start.launch(key, variant='heretic')))
