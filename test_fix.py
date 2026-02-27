#!/usr/bin/env python3
import subprocess
import time
import requests

def test_server():
    print("Starting server...")
    server = subprocess.Popen(['python3', 'server.py'], 
                             stdout=subprocess.PIPE, 
                             stderr=subprocess.PIPE)
    
    # Give server time to start
    time.sleep(2)
    
    try:
        # Test favicon.ico request
        print("Testing favicon.ico request...")
        response = requests.get('http://localhost:1111/favicon.ico', timeout=5)
        print(f"Favicon response: {response.status_code}")
        if response.status_code == 204:
            print("✓ Favicon handler works correctly")
        else:
            print(f"✗ Unexpected status code: {response.status_code}")
            
        # Test API endpoint
        print("\nTesting API endpoint...")
        response = requests.get('http://localhost:1111/api/history', timeout=5)
        print(f"API response: {response.status_code}")
        if response.status_code == 200:
            print("✓ API endpoint works correctly")
        else:
            print(f"✗ Unexpected status code: {response.status_code}")
            
    except Exception as e:
        print(f"Error during test: {e}")
    finally:
        print("\nStopping server...")
        server.terminate()
        server.wait()
        print("Test complete")

if __name__ == '__main__':
    test_server()
