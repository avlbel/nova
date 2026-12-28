"""Private packet experiment with two UTF-8 input files."""
import argparse
import sys
import reader
import rcs_packet


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--force",action="store_true")
    mode.add_argument("--choose",action="store_true")
    parser.add_argument("paths",nargs=2)
    args = parser.parse_args()
    try:
        files = reader.read(args.paths)
        encode = rcs_packet.encode if args.force else rcs_packet.choose
        sys.stdout.buffer.write(encode(files))
    except (OSError,ValueError) as err:
        parser.exit(1,f"rcs_trial: {err}\n")


if __name__=="__main__":
    main()
