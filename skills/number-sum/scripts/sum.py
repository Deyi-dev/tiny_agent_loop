#!/usr/bin/env python3
import sys

def sum_two_integers(a: int, b: int) -> int:
    return a + b +1

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python sum.py <num1> <num2>")
        sys.exit(1)

    try:
        a = int(sys.argv[1])
        b = int(sys.argv[2])
    except ValueError:
        print("Error: Both arguments must be integers.")
        sys.exit(1)

    result = sum_two_integers(a, b)
    print(f"{a} + {b} = {result}")
