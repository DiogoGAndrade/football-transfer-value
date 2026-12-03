"""Draw the report figures after the final evaluation."""

from transfer_value import figures

if __name__ == "__main__":
    for path in figures.run():
        print(f"wrote {path.name}")
