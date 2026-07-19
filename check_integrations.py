import os
from dotenv import load_dotenv

# Load env variables
load_dotenv()

def check_twilio():
    sid = os.getenv("TWILIO_ACCOUNT_SID")
    token = os.getenv("TWILIO_AUTH_TOKEN")
    if not sid or sid == "your_twilio_account_sid":
        return False, "Twilio SID is not set or is a placeholder."
    
    try:
        from twilio.rest import Client
        client = Client(sid, token)
        # Attempt to fetch account details to verify credentials
        account = client.api.accounts(sid).fetch()
        return True, f"Twilio is working! Account status: {account.status}"
    except ImportError:
        return False, "Twilio package is not installed."
    except Exception as e:
        return False, f"Twilio error: {str(e)}"

def check_instagram():
    username = os.getenv("INSTAGRAM_USERNAME")
    password = os.getenv("INSTAGRAM_PASSWORD")
    if not username or username == "your_instagram_username":
        return False, "Instagram username is not set or is a placeholder."
    
    try:
        from instagrapi import Client
        cl = Client()
        cl.login(username, password)
        return True, f"Instagram is working! Logged in as: {username}"
    except ImportError:
        return False, "Instagrapi package is not installed."
    except Exception as e:
        return False, f"Instagram error: {str(e)}"

if __name__ == "__main__":
    print("--- Twilio Integration Check ---")
    twilio_ok, twilio_msg = check_twilio()
    print(f"[{'PASS' if twilio_ok else 'FAIL'}] {twilio_msg}")
    
    print("\n--- Instagram Integration Check ---")
    insta_ok, insta_msg = check_instagram()
    print(f"[{'PASS' if insta_ok else 'FAIL'}] {insta_msg}")
