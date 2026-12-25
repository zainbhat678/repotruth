"""Example CLI."""

import argparse


def main() -> int:
    parser = argparse.ArgumentParser(prog="goodproject")
    parser.add_argument("--verbose", action="store_true")
    parser.parse_args()
    print("hello")
    return 0
