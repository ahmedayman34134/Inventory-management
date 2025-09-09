#!/usr/bin/env python3
"""
Simple script to restart the inventory management server
Kills any existing Python processes and starts a fresh server
"""

import subprocess
import sys
import time
import os

def kill_existing_processes():
    """Kill any existing Python processes"""
    try:
        # For Windows
        subprocess.run(['taskkill', '/F', '/IM', 'python.exe'], 
                      capture_output=True, check=False)
        subprocess.run(['taskkill', '/F', '/IM', 'python3.exe'], 
                      capture_output=True, check=False)
        print("✅ Killed existing Python processes")
        time.sleep(1)
    except Exception as e:
        print(f"⚠️  Warning: {e}")

def start_server():
    """Start the FastAPI server"""
    try:
        print("🚀 Starting Simple Inventory Management System...")
        print("📍 Access at: http://127.0.0.1:8000")
        print("👤 Default login: admin / admin123")
        print("🔄 Press Ctrl+C to stop the server")
        print("-" * 50)
        
        # Start the server
        subprocess.run([sys.executable, 'main.py'], check=True)
        
    except KeyboardInterrupt:
        print("\n🛑 Server stopped by user")
    except Exception as e:
        print(f"❌ Error starting server: {e}")
        return 1
    
    return 0

if __name__ == "__main__":
    # Change to script directory
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    
    print("🔄 Restarting Inventory Management Server...")
    kill_existing_processes()
    exit_code = start_server()
    sys.exit(exit_code)
