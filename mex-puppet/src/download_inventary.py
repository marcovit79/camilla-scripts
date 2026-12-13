import argparse
import glob
import os
import sys
import time
from datetime import datetime, timedelta

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
  sys.path.insert(0, SRC_DIR)

from MexalPupet import MexalPuppet
from utils.Logger import Logger
from utils.Prompter import Prompter


SUPPORTED_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%Y%m%d")
DEFAULT_MAX_RETRIES = 5


def find_existing_inventory_files(download_dir, ref_date):
  ref_date_str = ref_date.strftime("%Y%m%d")
  pattern = os.path.join(download_dir, f"inventory_{ref_date_str}_*.csv")
  matches = [
    path
    for path in sorted(glob.glob(pattern))
    if os.path.isfile(path) and os.path.getsize(path) > 0
  ]
  return matches


def parse_date(date_str):
  value = date_str.strip()
  for fmt in SUPPORTED_DATE_FORMATS:
    try:
      return datetime.strptime(value, fmt)
    except ValueError:
      continue
  raise ValueError(
    f"Invalid date '{date_str}'. Supported formats: YYYY-MM-DD, DD/MM/YYYY, YYYYMMDD."
  )


def build_date_range(ref_date_from, ref_date_to, step_days=1):
  if step_days < 1:
    raise ValueError("step_days must be >= 1.")
  if ref_date_from > ref_date_to:
    raise ValueError(
      f"refDateFrom ({ref_date_from.strftime('%Y-%m-%d')}) must be <= "
      f"refDateTo ({ref_date_to.strftime('%Y-%m-%d')})."
    )

  dates = []
  current = ref_date_from
  delta = timedelta(days=step_days)
  while current <= ref_date_to:
    dates.append(current)
    current += delta
  return dates


def resolve_download_dir(dest_folder=None):
  base_download_dir = os.environ.get("DOWNLOAD_DIR", "").strip()
  if dest_folder and dest_folder.strip():
    target = dest_folder.strip()
    if not base_download_dir:
      abs_target = os.path.abspath(target)
      base_download_dir = os.path.dirname(abs_target)
      download_dir = abs_target
    else:
      download_dir = target
  else:
    if not base_download_dir:
      raise ValueError(
        "Environment variable DOWNLOAD_DIR must be set (or provide --dest-folder)."
      )
    startup_date = datetime.now().strftime("%Y-%m-%d")
    download_dir = os.path.join(base_download_dir, startup_date)

  return base_download_dir, download_dir


def parse_args(argv=None):
  parser = argparse.ArgumentParser(
    description=(
      "Download Mexal inventory reports using MexalPuppet for reference dates "
      "between refDateFrom and refDateTo (inclusive)."
    )
  )
  parser.add_argument(
    "--refDateFrom",
    dest="ref_date_from",
    help="Start reference date (YYYY-MM-DD, DD/MM/YYYY, or YYYYMMDD).",
  )
  parser.add_argument(
    "--refDateTo",
    dest="ref_date_to",
    help="End reference date (YYYY-MM-DD, DD/MM/YYYY, or YYYYMMDD).",
  )
  parser.add_argument(
    "--step-days",
    type=int,
    default=1,
    help="Number of days between consecutive reference dates (default: 1; use 7 for weekly).",
  )
  parser.add_argument(
    "--dest-folder",
    default=None,
    help="Output folder for downloaded inventory files (defaults to $DOWNLOAD_DIR/<YYYY-MM-DD>).",
  )
  parser.add_argument(
    "--max-retries",
    type=int,
    default=DEFAULT_MAX_RETRIES,
    help=f"Maximum export attempts per reference date when the file is missing (default: {DEFAULT_MAX_RETRIES}).",
  )
  keep_open_group = parser.add_mutually_exclusive_group()
  keep_open_group.add_argument(
    "--keep-open",
    dest="keep_open",
    action="store_true",
    default=True,
    help="Keep the Firefox browser window open after completing all downloads (default: True).",
  )
  keep_open_group.add_argument(
    "--no-keep-open",
    dest="keep_open",
    action="store_false",
    help="Automatically close the Firefox browser window after completing all downloads.",
  )
  parser.add_argument(
    "dates",
    nargs="*",
    metavar="DATE",
    help="Optional positional alternative: refDateFrom refDateTo.",
  )

  args = parser.parse_args(argv)

  if args.dates:
    if len(args.dates) != 2:
      parser.error("Provide exactly 2 positional dates: refDateFrom refDateTo.")
    if not args.ref_date_from:
      args.ref_date_from = args.dates[0]
    if not args.ref_date_to:
      args.ref_date_to = args.dates[1]

  if not args.ref_date_from or not args.ref_date_to:
    parser.error(
      "Both refDateFrom and refDateTo are required (pass --refDateFrom and --refDateTo, "
      "or two positional date arguments)."
    )

  return args


def download_inventory_range(
  ref_date_from,
  ref_date_to,
  step_days=1,
  dest_folder=None,
  keep_open=True,
  max_retries=DEFAULT_MAX_RETRIES,
):
  if max_retries < 1:
    raise ValueError("max_retries must be >= 1.")

  dates = build_date_range(ref_date_from, ref_date_to, step_days=step_days)
  base_download_dir, requested_download_dir = resolve_download_dir(dest_folder)

  prompter = Prompter()
  logger = Logger(prompter)

  puppet = MexalPuppet(logger, base_download_dir, requested_download_dir)
  download_dir = puppet.download_dir

  logger.info(
    f"Preparing to download {len(dates)} inventory report(s) "
    f"from {ref_date_from.strftime('%Y-%m-%d')} to {ref_date_to.strftime('%Y-%m-%d')} "
    f"(step={step_days} day(s), max_retries={max_retries}) into '{download_dir}'."
  )
  try:
    puppet.go_to_login_page()
    prompter.prompt(
      "Enter your Mexal password in the Firefox window, then press Enter to continue..."
    )
    puppet.do_login_and_choose_role()

    total = len(dates)
    skipped_dates = []
    downloaded_dates = []
    failed_dates = []

    for idx, ref_date in enumerate(dates, start=1):
      ref_date_label = ref_date.strftime("%Y-%m-%d")

      existing_files = find_existing_inventory_files(download_dir, ref_date)
      if existing_files:
        logger.info(
          f"[{idx}/{total}] Inventory for reference date {ref_date_label} already exists "
          f"({os.path.basename(existing_files[0])}); skipping download."
        )
        skipped_dates.append(ref_date_label)
        continue

      downloaded = False
      for attempt in range(1, max_retries + 1):
        logger.info(
          f"[{idx}/{total}] Exporting inventory for reference date "
          f"{ref_date_label} ({ref_date.strftime('%d/%m/%Y')}) "
          f"(attempt {attempt}/{max_retries}) ..."
        )
        puppet.export_inventario(ref_date)

        created_files = find_existing_inventory_files(download_dir, ref_date)
        if created_files:
          logger.info(
            f"[{idx}/{total}] Inventory for reference date {ref_date_label} downloaded "
            f"({os.path.basename(created_files[0])})."
          )
          downloaded = True
          downloaded_dates.append(ref_date_label)
          break

        logger.warn(
          f"[{idx}/{total}] Inventory file for reference date {ref_date_label} not found "
          f"after attempt {attempt}/{max_retries}."
        )
        if attempt < max_retries:
          if getattr(puppet, "menu_bar", None) is not None:
            try:
              puppet.menu_bar.reinit()
            except Exception:
              pass
          time.sleep(2)

      if not downloaded:
        logger.error(
          f"[{idx}/{total}] Failed to download inventory for reference date "
          f"{ref_date_label} after {max_retries} attempt(s)."
        )
        failed_dates.append(ref_date_label)

    logger.info(
      f"Finished inventory run: {len(downloaded_dates)} downloaded, "
      f"{len(skipped_dates)} skipped, {len(failed_dates)} failed."
    )
    if failed_dates:
      logger.warn(f"Failed reference dates: {', '.join(failed_dates)}")
    
    puppet.do_logout()
    puppet.do_logout() # To be sure
    puppet.do_logout() # To be more sure
  finally:
    if not keep_open and getattr(puppet, "driver", None) is not None:
      logger.info("Closing Firefox browser ...")
      try:
        puppet.driver.quit()
      except Exception as e:
        logger.warn(f"Error closing Firefox browser: {e}")
    else:
      prompter.prompt("Manually logout and close brower. After that press enter ...")

def main(argv=None):
  args = parse_args(argv)
  ref_date_from = parse_date(args.ref_date_from)
  ref_date_to = parse_date(args.ref_date_to)

  download_inventory_range(
    ref_date_from=ref_date_from,
    ref_date_to=ref_date_to,
    step_days=args.step_days,
    dest_folder=args.dest_folder,
    keep_open=args.keep_open,
    max_retries=args.max_retries,
  )


if __name__ == "__main__":
  main()
