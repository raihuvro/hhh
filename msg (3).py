#!/usr/bin/env python3
import argparse
import json
import os
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright


def parse_messages(input_list):
    """
    Parse messages from input list.
    Handles JSON-lines format (one JSON string per line)
    or fallback to manual split by & or 'and'
    """
    if not input_list:
        return []
    
    if len(input_list) == 1:
        content = input_list[0]
        
        if content.endswith('.txt') and os.path.isfile(content):
            with open(content, 'r', encoding='utf-8') as f:
                content = f.read()
        
        try:
            lines = [line.strip() for line in content.split('\n') if line.strip()]
            messages = []
            for line in lines:
                try:
                    msg = json.loads(line)
                    if isinstance(msg, str):
                        messages.append(msg)
                except:
                    if line.strip():
                        messages.append(line)
            if messages:
                return messages
        except:
            pass
        
        content = (content
            .replace('︰', '&')
            .replace('︱', '&')
            .replace('︲', '&')
            .replace('︳', '&')
            .replace('︴', '&')
            .replace('＆', '&')
            .replace('𝐚𝐧𝐝', 'and')
            .replace('𝙖𝙣𝙙', 'and')
            .replace('𝒂𝒏𝒅', 'and')
            .replace('𝑎𝑛𝑑', 'and')
            .replace('ꓯ𝐧ꓒ', 'and')
            .replace('ꓸ', '&')
            .replace('︔', '&')
        )

        pattern = r'\s*(?:&|\band\b)\s*'
        parts = [part.strip() for part in re.split(pattern, content, flags=re.IGNORECASE) if part.strip()]
        return parts
    
    return input_list


def sanitize_input(input_list):
    """Sanitize input from bot/shell truncation"""
    if isinstance(input_list, list):
        return input_list
    return [input_list] if input_list else []


def sender(tab_id, args, messages, headless, storage_path):
    """Ultra-fast parallel sender - all tabs send at maximum speed with zero overhead"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(storage_state=storage_path)
        page = context.new_page()
        
        dm_selector = 'div[role="textbox"][aria-label="Message"]'
        
        try:
            page.goto(args.thread_url, timeout=60000)
            page.wait_for_selector(dm_selector, timeout=30000)
        except:
            pass
        
        current_page = page
        cycle_start = time.time()
        new_page = None
        preloaded_this_cycle = False
        msg_index = 0
        reload_interval = 25
        preload_time = 18
        
        while True:
            elapsed = time.time() - cycle_start
            
            # RELOAD CYCLE: swap page every 25s
            if elapsed >= reload_interval:
                if new_page is not None:
                    try:
                        current_page.close()
                    except:
                        pass
                    current_page = new_page
                else:
                    try:
                        current_page.reload(timeout=20000)
                        current_page.wait_for_selector(dm_selector, timeout=10000)
                    except:
                        try:
                            current_page.goto(args.thread_url, timeout=30000)
                            current_page.wait_for_selector(dm_selector, timeout=15000)
                        except:
                            pass
                cycle_start = time.time()
                new_page = None
                preloaded_this_cycle = False
                continue
            
            # PRELOAD: start new page at 18s
            if elapsed >= preload_time and not preloaded_this_cycle:
                preloaded_this_cycle = True
                try:
                    new_page = context.new_page()
                    new_page.goto(args.thread_url, timeout=20000)
                    new_page.wait_for_selector(dm_selector, timeout=10000)
                except:
                    new_page = None
            
            # SEND: zero delay, maximum speed
            msg = messages[msg_index % len(messages)]
            
            try:
                try:
                    current_page.click(dm_selector)
                except:
                    pass
                try:
                    current_page.fill(dm_selector, msg)
                except:
                    pass
                try:
                    current_page.press(dm_selector, 'Enter')
                except:
                    try:
                        current_page.keyboard.press('Enter')
                    except:
                        pass
            except:
                pass
            
            msg_index += 1


def main():
    parser = argparse.ArgumentParser(description="Instagram DM Auto Sender")
    parser.add_argument('--username', required=False, help='Instagram username')
    parser.add_argument('--password', required=False, help='Instagram password')
    parser.add_argument('--thread-url', required=True, help='Full Instagram direct thread URL')
    parser.add_argument('--names', nargs='+', required=True, help='Messages')
    parser.add_argument('--headless', default='true', choices=['true', 'false'], help='Headless mode')
    parser.add_argument('--storage-state', required=True, help='Path to storage state JSON')
    parser.add_argument('--tabs', type=int, default=1, help='Number of parallel tabs')
    parser.add_argument('--speed', default='normal', choices=['normal', 'fast'], help='Sending speed')
    args = parser.parse_args()
    args.names = sanitize_input(args.names)
    
    headless = args.headless == 'true'
    storage_path = args.storage_state
    do_login = not os.path.exists(storage_path)
    
    if do_login:
        if not args.username or not args.password:
            print("Error: Username and password required for initial login.")
            return
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=headless)
            context = browser.new_context()
            page = context.new_page()
            try:
                page.goto("https://www.instagram.com/", timeout=60000)
                page.wait_for_selector('input[name="username"]', timeout=30000)
                page.fill('input[name="username"]', args.username)
                page.fill('input[name="password"]', args.password)
                page.click('button[type="submit"]')
                page.wait_for_url("**/home**", timeout=60000)
                context.storage_state(path=storage_path)
            except Exception as e:
                print(f"Login error: {e}")
                return
            finally:
                browser.close()
    
    try:
        messages = parse_messages(args.names)
    except ValueError as e:
        print(f"Error: {e}")
        return
    
    if not messages:
        print("Error: No messages")
        return
    
    print(f"[OK] {len(messages)} messages loaded")
    
    tabs = min(max(args.tabs, 1), 5)
    threads = []
    
    for i in range(tabs):
        t = threading.Thread(target=sender, args=(i + 1, args, messages, headless, storage_path), daemon=True)
        t.start()
        threads.append(t)
    
    print(f"[OK] {tabs} tabs started - SENDING")
    
    try:
        for t in threads:
            t.join()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
