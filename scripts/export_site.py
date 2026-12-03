"""Write the aggregates behind the static site. It fits and scores nothing."""

from transfer_value import site_export

if __name__ == "__main__":
    for path in site_export.run():
        print(f"wrote {path.name}")
