import threading
import time
from netmiko import ConnectHandler
from netmiko.exceptions import NetmikoTimeoutException, NetmikoAuthenticationException
import csv
from queue import Queue
import getpass
import re
import datetime # Import the datetime module

def send_command_to_device(host, username, password, command, results_queue):
    """
    Connects to a Cisco device via SSH, with a Telnet fallback, and extracts PID/SN pairs.

    Args:
        host (str): The management IP address of the device.
        username (str): The username for authentication.
        password (str): The password for authentication.
        command (str): The command to be executed on the device.
        results_queue (Queue): A queue to store the results from each thread.
    """
    base_result = {
        'ip': host,
        'status': 'Failure',
        'error': ''
    }

    try:
        # --- Attempt SSH Connection ---
        print(f"Attempting SSH connection to {host}...")
        device_params = {
            'device_type': 'cisco_ios',
            'host': host,
            'username': username,
            'password': password,
        }
        with ConnectHandler(**device_params) as net_connect:
            output = net_connect.send_command(command)
            base_result['status'] = 'Success (SSH)'
            print(f"Successfully connected to {host} via SSH.")
    except (NetmikoTimeoutException, NetmikoAuthenticationException) as e:
        print(f"SSH failed for {host}. Trying Telnet...")
        # --- Attempt Telnet Connection as Fallback ---
        try:
            device_params = {
                'device_type': 'cisco_ios_telnet',
                'host': host,
                'username': username,
                'password': password,
            }
            with ConnectHandler(**device_params) as net_connect:
                output = net_connect.send_command(command)
                base_result['status'] = 'Success (Telnet)'
                print(f"Successfully connected to {host} via Telnet.")
        except Exception as e:
            # Both SSH and Telnet failed
            print(f"Telnet also failed for {host}: {e}")
            base_result['error'] = f"Failed to connect via both SSH and Telnet: {str(e)}"
            output = None
    except Exception as e:
        # A general error occurred during the initial SSH attempt
        print(f"General error on {host}: {e}")
        base_result['error'] = f"General connection error: {str(e)}"
        output = None

    if output:
        # Logic to parse the output if a connection was successful
        pid_sn_pairs = re.findall(r"PID:\s*(\S+).*?SN:\s*(\S+)", output, re.DOTALL)
        if not pid_sn_pairs:
            results_queue.put({**base_result, 'product_id': 'Not Found', 'serial_number': 'Not Found', 'error': 'None'})
        else:
            for pid, sn in pid_sn_pairs:
                results_queue.put({**base_result, 'product_id': pid.strip(), 'serial_number': sn.strip(), 'error': 'None'})
    else:
        # If no output (failed connection), put the base_result with its error
        results_queue.put({**base_result, 'product_id': 'N/A', 'serial_number': 'N/A'})

def create_csv_report(results, filename):
    """
    Creates a CSV file from the collected results, with one row per PID/SN pair.
    """
    with open(filename, mode='w', newline='') as file:
        writer = csv.writer(file)
        headers = ["Management IP", "Product ID", "Serial Number", "Script Status", "Error Message"]
        writer.writerow(headers)
        for row_data in results:
            writer.writerow([
                row_data['ip'],
                row_data.get('product_id', 'N/A'),
                row_data.get('serial_number', 'N/A'),
                row_data['status'],
                row_data['error']
            ])
    print(f"\nInventory report saved to {filename}")

def run_on_ip_range(start_ip, end_ip, username, password, command):
    """
    Executes a command on a single IP address range using threading.
    Returns the list of results for that range.
    """
    start_octet = int(start_ip.split('.')[-1])
    end_octet = int(end_ip.split('.')[-1])
    ip_prefix = '.'.join(start_ip.split('.')[:-1])
    
    threads = []
    results_queue = Queue()
    print(f"\nProcessing IP range from {start_ip} to {end_ip}...")
    start_time = time.time()
    
    for i in range(start_octet, end_octet + 1):
        ip = f"{ip_prefix}.{i}"
        thread = threading.Thread(target=send_command_to_device, args=(ip, username, password, command, results_queue))
        threads.append(thread)
        thread.start()
    
    for thread in threads:
        thread.join()
    
    end_time = time.time()
    print(f"\nRange completed in {end_time - start_time:.2f} seconds.")
    
    all_results = []
    while not results_queue.empty():
        all_results.append(results_queue.get())
    
    return all_results

def run_on_multiple_ip_ranges(ip_ranges, command):
    """
    Executes the task on multiple IP address ranges, prompting for credentials for each range.
    """
    consolidated_results = []
    
    for start, end in ip_ranges:
        print(f"\n Please enter credentials for the range: {start} - {end}")
        device_username = input("Enter username: ")
        device_password = getpass.getpass("Enter password: ")
        
        results_from_range = run_on_ip_range(start, end, device_username, device_password, command)
        consolidated_results.extend(results_from_range)
    
    # Generate a timestamp for the report file
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    filename = f"network_inventory_report_{timestamp}.csv"
    
    # Create one final report with all results
    create_csv_report(consolidated_results, filename)

if __name__ == '__main__':
    # Define a list of IP range tuples (start_ip, end_ip)
    ip_ranges_to_scan = [
       ("192.168.1.1", "192.168.1.4"),
        ("192.168.1.5", "192.168.1.254"),
        ("192.168.2.1", "192.168.2.4"),
        ("192.168.2.5", "192.168.2.254"), 
        ("10.0.3.1", "10.0.3.4"),
        ("10.0.3.5", "10.0.3.254"),
        ("10.0.157.1", "10.0.157.4"),
        ("10.0.157.5", "10.0.157.254"),
        ("10.0.63.1", "10.0.63.4"),
        ("10.0.63.5", "10.0.63.254")          
    ]
    device_command = "show inventory"
    
    run_on_multiple_ip_ranges(ip_ranges_to_scan, device_command)
