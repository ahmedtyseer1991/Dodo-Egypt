import os
import random
import string
import sys
import threading
import time
from colorama import Fore, init
from playwright.sync_api import sync_playwright

# تفعيل الألوان في الطرفية
init(autoreset=True)

# قفل لطباعة النتائج بشكل منظم منعاً لتداخل الأسطر بين الـ Threads
print_lock = threading.Lock()


def parse_phone_number(raw_number):
  clean = raw_number.strip()
  if not clean.startswith("+"):
    clean = "+" + clean

  known_prefixes = [
      "+971",
      "+996",
      "+966",
      "+965",
      "+974",
      "+973",
      "+968",
      "+962",
      "+961",
      "+963",
      "+964",
      "+970",
      "+972",
      "+249",
      "+212",
      "+213",
      "+216",
      "+218",
      "+20",
      "+90",
      "+44",
      "+49",
      "+33",
      "+39",
      "+34",
      "+7",
      "+1",
  ]

  for pref in known_prefixes:
    if clean.startswith(pref):
      return pref, clean[len(pref) :]

  return clean[:4], clean[4:]


def process_single_number(phone_prefix, local_number):
  current_country = "eg"

  proxy_config = {
      "server": "http://proxy.geonode.io:9000",
      "username": f"geonode_NM8uz1Cb0c-country-{current_country}",
      "password": "f87855bf-9a20-4a48-94c6-9b836e92fc45",
  }

  # إنشاء نسخة Playwright مستقلة داخل كل Thread
  with sync_playwright() as p:
    browser = None
    try:
      browser = p.chromium.launch(
          headless=True,
          proxy=proxy_config,
          args=[
              "--ignore-certificate-errors",
              "--disable-gpu",
              "--no-sandbox",
              "--disable-dev-shm-usage",
          ],
      )

      context = browser.new_context(
          user_agent=(
              "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
              " (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
          ),
          ignore_https_errors=True,
      )

      page = context.new_page()

      # منع تحميل الصور لتسريع الصفحة وتوفير الإنترنت
      page.route(
          "**/*",
          lambda route: (
              route.abort()
              if route.request.resource_type in ["image", "media", "font"]
              else route.continue_()
          ),
      )

      page.goto(
          "https://dodopizza.qa/doha",
          wait_until="domcontentloaded",
          timeout=30000,
      )

      # محاولة النقر خارج الصندوق المنبثق فور ظهور الصفحة لإغلاقه
      try:
        page.wait_for_timeout(2000)
        page.mouse.click(10, 10)
        page.wait_for_timeout(1000)
      except:
        pass

      # 1. الاستمرار في الضغط على زر Log in حتى يفتح فعلياً
      login_success = False
      start_time = time.time()
      while time.time() - start_time < 15:
        try:
          login_btn = page.locator("button:has-text('Log in')").first
          if login_btn.is_visible(timeout=1000):
            login_btn.click(force=True)
            page.wait_for_timeout(1000)
            if page.locator("button:has-text('+')").first.is_visible(
                timeout=1000
            ):
              login_success = True
              break
        except:
          pass
        try:
          page.mouse.click(10, 10)
        except:
          pass
        time.sleep(1)

      if not login_success:
        login_btn = page.locator("button:has-text('Log in')").first
        login_btn.click(force=True)

      # 2. اختيار كود الدولة
      prefix_btn = page.locator("button:has-text('+')").first
      prefix_btn.wait_for(state="visible", timeout=10000)
      prefix_btn.click(force=True)
      page.wait_for_timeout(500)

      target_option = page.locator(f"text='{phone_prefix}'").first
      if target_option.is_visible(timeout=3000):
        target_option.click(force=True)
      else:
        search_input = page.locator(
            "input[placeholder*='Search'], input[type='text']"
        ).last
        if search_input.is_visible(timeout=2000):
          search_input.fill(phone_prefix.replace("+", ""))
          page.wait_for_timeout(500)
          page.locator(f"text='{phone_prefix}'").first.click(force=True)
        else:
          return False, "Prefix not found"

      page.wait_for_timeout(500)

      # 3. إدخال الرقم المحلي
      phone_input = page.locator("input[placeholder='Cell phone']").first
      phone_input.wait_for(state="visible", timeout=8000)
      phone_input.click()
      phone_input.fill(local_number)

      # 4. الضغط على Continue
      continue_btn = page.locator("button:has-text('Continue')").first
      continue_btn.wait_for(state="visible", timeout=8000)
      continue_btn.click(force=True)

      # 5. التحقق الصارم من ظهور خانة الرمز
      page.wait_for_timeout(3000)
      try:
        code_input = page.locator(
            "input[autocomplete='one-time-code'], "
            "input[placeholder*='Code'], "
            "input[maxlength='4'], "
            "input[maxlength='6'], "
            "input[data-testid*='code']"
        ).first

        if code_input.is_visible(timeout=5000):
          return True, "Success"
      except:
        pass

      return False, "Code input did not appear"

    except Exception as e:
      return False, str(e)
    finally:
      if browser:
        try:
          browser.close()
        except:
          pass


def worker_thread(numbers_chunk, start_index, stats_dict):
  for i, raw_num in enumerate(numbers_chunk):
    current_index = start_index + i
    prefix, local_num = parse_phone_number(raw_num)
    success, err_msg = process_single_number(prefix, local_num)

    progress_str = f"[{current_index}]"

    with print_lock:
      if success:
        stats_dict["success"] += 1
        print(
            f"{progress_str} {Fore.GREEN}[✔] {raw_num}"
            f" {Fore.LIGHTBLACK_EX}-> Sent Successfully"
        )
      else:
        stats_dict["fail"] += 1
        short_err = err_msg.split("\n")[0][:35]
        print(
            f"{progress_str} {Fore.RED}[✖] {raw_num}"
            f" {Fore.YELLOW}-> Failed ({short_err})"
        )


def main():
  file_path = "number.txt"

  if not os.path.exists(file_path):
    print(f"{Fore.RED}[!] File '{file_path}' not found!")
    return

  with open(file_path, "r", encoding="utf-8") as f:
    numbers = [line.strip() for line in f if line.strip()]

  if not numbers:
    print(f"{Fore.RED}[!] '{file_path}' is empty!")
    return

  print(
      f"{Fore.CYAN}[*] Using Proxy Country: Egypt (eg) | Mode: Headless | 5"
      " Threads"
  )
  print(f"\n{Fore.CYAN}[*] Processing {len(numbers)} numbers using 5 threads...\n")
  print("=" * 45)

  stats = {"success": 0, "fail": 0}

  num_threads = 5
  chunk_size = len(numbers) // num_threads
  threads = []

  try:
    for i in range(num_threads):
      start_idx = i * chunk_size
      if i == num_threads - 1:
        end_idx = len(numbers)
      else:
        end_idx = (i + 1) * chunk_size

      chunk = numbers[start_idx:end_idx]
      if not chunk:
        continue

      t = threading.Thread(
          target=worker_thread,
          args=(chunk, start_idx + 1, stats),
      )
      threads.append(t)
      t.start()

    for t in threads:
      t.join()

  except KeyboardInterrupt:
    print(f"\n\n{Fore.YELLOW}[!] Process interrupted by user.")

  print("\n" + "=" * 45)
  print(f"{Fore.CYAN}                 SUMMARY STATS                ")
  print("=" * 45)
  print(f"{Fore.GREEN} [☺] Successful : {stats['success']}")
  print(f"{Fore.RED} [X] Failed     : {stats['fail']}")
  print("=" * 45)


if __name__ == "__main__":
  main()