"""Draws the case numbers for one company. Nobody chooses the seed: it is the study's
name, the company's code and its total. Anyone can repeat it.
Usage: python3 draw.py E01 214"""
import hashlib, sys

def draw(code, total, how_many=40):
    seed = f"memora-real-cases-1|{code}|{total}"
    rank = lambda i: hashlib.sha256(f"{seed}|{i}".encode()).hexdigest()
    return sorted(range(1, total + 1), key=rank)[:how_many]

if __name__ == "__main__":
    print(" ".join(map(str, draw(sys.argv[1], int(sys.argv[2])))))
