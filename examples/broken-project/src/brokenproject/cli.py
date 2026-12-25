"""Example CLI without the documented flag."""

import argparse


def main() -> int:
    parser = argparse.ArgumentParser(prog="brokenproject")
    parser.add_argument("--verbose", action="store_true")
    parser.parse_args()
    return 0
