"""
Download Neosemantics plugin for Neo4j
"""
import urllib.request
import os

url = "https://github.com/neo4j-labs/neosemantics/releases/download/5.26.0/neosemantics-5.26.0.jar"
output_file = "neosemantics-5.26.0.jar"

print("Downloading Neosemantics plugin...")
print(f"URL: {url}")
print(f"Output: {output_file}")

try:
    urllib.request.urlretrieve(url, output_file)
    file_size = os.path.getsize(output_file) / (1024 * 1024)
    print(f"\nDownloaded successfully!")
    print(f"File size: {file_size:.2f} MB")
    print(f"\nNow run: .\\install_n10s_manual.ps1")
except Exception as e:
    print(f"Error: {e}")
    print("\nPlease download manually from:")
    print(url)
