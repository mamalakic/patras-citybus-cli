"""
Patras CityBus CLI
------------------
Fetches scheduled or live bus times for Patras from the CityBus API.
Greek output supported.
"""
import argparse
import datetime
import re
import sys
import requests
import json
import pathlib
import os
import math
from colorama import init, Fore, Back, Style
import shutil

API_URL = "https://rest.citybus.gr/api/v1/el/112/trips/stop/{stop}/day/{day}"
LIVE_URL = "https://rest.citybus.gr/api/v1/el/112/stops/live/{stop}"
STOPS_URL = "https://rest.citybus.gr/api/v1/el/112/stops"
MAIN_URL = "https://patra.citybus.gr/el/stops"

USER_DATA_DIR = os.path.join(os.path.dirname(__file__), 'user_data')
CONFIG_FILE = os.path.join(USER_DATA_DIR, 'citybus_config.json')
LINECODE_MAP_FILE = os.path.join(USER_DATA_DIR, 'linecode_map.json')
BOOKMARKS_FILE = os.path.join(USER_DATA_DIR, 'bookmarks.json')
STOPS_DATA_FILE = os.path.join(USER_DATA_DIR, 'stops_data.json')

# Ensure user_data directory exists
os.makedirs(USER_DATA_DIR, exist_ok=True)

# API day index: 0=Sunday, 1=Monday, ..., 6=Saturday
DAY_NAMES = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']


def current_api_day():
    """Return today's API day index (0=Sunday ... 6=Saturday)."""
    return datetime.datetime.now().isoweekday() % 7


def _make_headers():
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Referer": "https://patra.citybus.gr/",
        "Origin": "https://patra.citybus.gr"
    }

def get_bearer_token():
    """Extract Bearer token from the main website's JavaScript."""
    try:
        session = requests.Session()
        response = session.get(MAIN_URL)
        response.raise_for_status()
        match = re.search(r"const token = '([^']+)'", response.text)
        if match:
            return match.group(1)
        print("No Bearer token found in page JavaScript", file=sys.stderr)
        sys.exit(1)
    except requests.RequestException as e:
        print(f"Error getting Bearer token: {e}", file=sys.stderr)
        sys.exit(1)


def fetch_bus_times(stop, day):
    """Fetch scheduled bus times for a stop and day."""
    url = API_URL.format(stop=stop, day=day)
    headers = _make_headers()
    headers["Authorization"] = f"Bearer {get_bearer_token()}"
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        return response.json()
    except requests.HTTPError as e:
        if response.status_code == 401:
            print('401 Unauthorized - Token may be expired', file=sys.stderr)
        else:
            print(f"Error fetching data: {e}", file=sys.stderr)
        sys.exit(1)
    except requests.RequestException as e:
        print(f"Error fetching data: {e}", file=sys.stderr)
        sys.exit(1)


def fetch_bus_times_live(stop):
    """Fetch live bus times for a stop."""
    url = LIVE_URL.format(stop=stop)
    headers = _make_headers()
    headers["Authorization"] = f"Bearer {get_bearer_token()}"
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as e:
        print(f"Error fetching live data: {e}", file=sys.stderr)
        sys.exit(1)


def load_config():
    """Load config from file, or return defaults."""
    defaults = {'stop': 430, 'day': current_api_day()}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, encoding='utf-8') as f:
                data = json.load(f)
                defaults.update({k: v for k, v in data.items() if k in defaults})
        except Exception as e:
            print(f"Warning: Could not read config file: {e}", file=sys.stderr)
    return defaults


def save_config(config):
    """Save config to file."""
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error saving config: {e}", file=sys.stderr)
        sys.exit(1)


def set_default_stop(stop_code):
    """Set the default stop in config."""
    config = load_config()
    config['stop'] = stop_code
    save_config(config)
    print(Fore.GREEN + f"Default stop set to {stop_code}")


def set_default_day(day):
    """Set the default day in config."""
    if day == 'today':
        config = load_config()
        config.pop('day', None)
        save_config(config)
        today = current_api_day()
        print(Fore.GREEN + f"Default day set to today ({today} - {DAY_NAMES[today]})")
        return
    try:
        day = int(day)
    except ValueError:
        print(Fore.RED + f"Error: Invalid day '{day}'")
        sys.exit(1)
    if day < 0 or day > 6:
        print(Fore.RED + "Error: Day must be between 0 (Sunday) and 6 (Saturday)")
        sys.exit(1)
    config = load_config()
    config['day'] = day
    save_config(config)
    print(Fore.GREEN + f"Default day set to {day} ({DAY_NAMES[day]})")


def haversine_distance(lat1, lon1, lat2, lon2):
    """
    Calculate the great circle distance between two points 
    on the earth (specified in decimal degrees).
    Returns distance in meters.
    """
    # Convert decimal degrees to radians
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    
    # Haversine formula
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
    c = 2 * math.asin(math.sqrt(a))
    
    # Radius of earth in meters
    r = 6371000
    return c * r


def format_distance(distance):
    """Format a distance in meters for display."""
    if distance < 1000:
        return f"{int(distance)}m"
    return f"{distance/1000:.2f}km"


def get_user_location():
    """
    Returns (latitude, longitude) tuple or None if location cannot be determined.
    """
    if not shutil.which('termux-location'):
        return None

    # Termux API (Android)
    try:
        import subprocess
        print('Locating...')
        result = subprocess.run(['termux-location', '-p', 'gps'], 
                              capture_output=True, text=True, timeout=10)
        if result.returncode == 0:
            location_data = json.loads(result.stdout)
            if 'latitude' in location_data and 'longitude' in location_data:
                lat = location_data['latitude']
                lon = location_data['longitude']
                print('Using GPS location from Termux API')
                return (lat, lon)
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError, 
            FileNotFoundError, PermissionError, ValueError, KeyError):
        pass
    except Exception:
        pass

    return None


def fetch_stops_data():
    """
    Fetch full stops data including GPS coordinates from the API.
    Returns a list of stop dictionaries with code, name, latitude, longitude.
    Caches the result in stops_data.json.
    """
    if os.path.exists(STOPS_DATA_FILE):
        with open(STOPS_DATA_FILE, encoding='utf-8') as f:
            return json.load(f)
    
    # Fetch from the CityBus API
    headers = _make_headers()
    headers["Authorization"] = f"Bearer {get_bearer_token()}"
    try:
        print('Fetching stops data from API...')
        response = requests.get(STOPS_URL, headers=headers)
        response.raise_for_status()
        stops = response.json()
    except requests.RequestException as e:
        print(f"Error fetching stops: {e}", file=sys.stderr)
        sys.exit(1)
    
    # Save full data
    with open(STOPS_DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(stops, f, ensure_ascii=False, indent=2)
    
    return stops


def fetch_stop_to_name_map():
    """
    Return a dict mapping stop code to stop name.
    If user_data/stop_name.json exists, load it.
    Otherwise, fetch from the CityBus API and create it.
    """
    stop_name_path = os.path.join(USER_DATA_DIR, 'stop_name.json')
    if os.path.exists(stop_name_path):
        with open(stop_name_path, encoding='utf-8') as f:
            return json.load(f)
    
    # Fetch full data and extract names
    stops = fetch_stops_data()
    stop_map = {str(stop['code']): stop['name'] for stop in stops}
    
    # Save name map for backward compatibility
    with open(stop_name_path, 'w', encoding='utf-8') as f:
        json.dump(stop_map, f, ensure_ascii=False, indent=2)
    
    return stop_map

def _hex_to_rgb(color):
    """Convert a #rrggbb color to an (r, g, b) tuple."""
    try:
        color = color.lstrip('#')
        if len(color) != 6:
            return None
        return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))
    except (AttributeError, TypeError, ValueError):
        return None


def style_line_code(code, line_color, text_color, width):
    """Pad and color a line code with the colors supplied by the API."""
    code = code.ljust(width)
    bg = _hex_to_rgb(line_color)
    fg = _hex_to_rgb(text_color) or (255, 255, 255)
    if not bg:
        return Style.BRIGHT + code + Style.NORMAL
    return (
        f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]}m"
        f"\x1b[48;2;{bg[0]};{bg[1]};{bg[2]}m"
        f"\x1b[1m{code}\x1b[0m"
    )


def _fit_text(text, width):
    """Trim text to width, breaking at a word boundary when possible."""
    text = str(text)
    if len(text) <= width:
        return text
    if width <= 1:
        return text[:width]
    cut = text[:width - 1]
    space = cut.rfind(' ')
    if space >= width // 2:
        cut = cut[:space]
    return cut.rstrip() + '…'


def _route_width(fixed_widths):
    """
    Width for the Route column so the table fits the terminal.
    fixed_widths: widths of the other columns in the same table.
    """
    # One pipe per column (leading pipe + one between each column)
    overhead = sum(fixed_widths) + len(fixed_widths) + 1
    columns = shutil.get_terminal_size((80, 20)).columns
    return max(12, min(30, columns - overhead))


def print_bus_times(bus_times, stop_code=None):
    """
    Print bus times in a table, handling both scheduled and live formats.
    """
    init(autoreset=True)
    # Countdown, Time, Line, Route
    col_widths = [6, 5, 8, _route_width([6, 5, 8])]
    if not bus_times:
        print(Fore.RED + Back.BLACK + Style.BRIGHT + "No bus times found.")
        return
    if isinstance(bus_times, dict) and 'vehicles' in bus_times:
        vehicles = bus_times['vehicles']
        if not vehicles:
            print(Fore.RED + Back.BLACK + Style.BRIGHT + "No live vehicles found.")
            return
        # Display stop name for live times
        if stop_code:
            stopname_map = fetch_stop_to_name_map()
            stop_name = stopname_map.get(str(stop_code), f"Stop {stop_code}")
            print(Fore.CYAN + Back.BLACK + Style.BRIGHT + stop_name)
        # Header
        print(Fore.YELLOW + Style.BRIGHT + f"|{'mm:ss':<{col_widths[0]}}|{'Time':<{col_widths[1]}}|{'Line':<{col_widths[2]}}|{'Route':<{col_widths[3]}}")
        now = datetime.datetime.now()
        for v in vehicles:
            mins = v.get('departureMins', 'N/A')
            seconds = v.get('departureSeconds', 0)
            route = _fit_text(v.get('routeName', 'N/A'), col_widths[3])
            linecode = str(v.get('lineCode', ''))[:col_widths[2]]
            try:
                total_seconds = int(mins) * 60 + int(seconds or 0)
            except (TypeError, ValueError):
                total_seconds = None
            if total_seconds is not None:
                total_seconds = max(total_seconds, 0)
                wait_str = f"{total_seconds // 60}:{total_seconds % 60:02d}"
                time_str = (now + datetime.timedelta(seconds=total_seconds)).strftime('%H:%M')
                if total_seconds <= 5 * 60:
                    color = Fore.RED + Style.BRIGHT
                elif total_seconds <= 15 * 60:
                    color = Fore.YELLOW + Style.BRIGHT
                else:
                    color = Fore.GREEN + Style.BRIGHT
            else:
                wait_str = 'N/A'
                time_str = 'N/A'
                color = Fore.WHITE + Style.BRIGHT
            line_part = style_line_code(linecode, v.get('lineColor'), v.get('lineTextColor'), col_widths[2])
            print(color + Back.BLACK + f"|{wait_str:>{col_widths[0]}}|{time_str:<{col_widths[1]}}|" +
                  line_part + color + Back.BLACK + f"|{route:<{col_widths[3]}}")
        return
    # Scheduled format (list)
    stop = bus_times[0].get('stopName', 'N/A')
    print(Fore.CYAN + Back.BLACK + Style.BRIGHT + stop)
    # Time, Line, Route
    col_widths = [5, 8, _route_width([5, 8])]
    print(Fore.YELLOW + Back.BLUE + Style.BRIGHT + f"|{'Time':<{col_widths[0]}}|{'Line':<{col_widths[1]}}|{'Route':<{col_widths[2]}}")
    for bus in bus_times:
        time = bus.get('tripTime', 'N/A')
        route = _fit_text(bus.get('routeName', 'N/A'), col_widths[2])
        linecode = str(bus.get('lineCode', ''))[:col_widths[1]]
        line_part = style_line_code(linecode, bus.get('lineColor'), bus.get('lineTextColor'), col_widths[1])
        print(Fore.GREEN + Back.BLACK + Style.BRIGHT + f"|{time:<{col_widths[0]}}|" +
              line_part + Fore.GREEN + Back.BLACK + Style.BRIGHT + f"|{route:<{col_widths[2]}}")

def print_stopname_map(stopname_map, query=None, distances=None):
    init(autoreset=True)
    entries = [
        (code, name) for code, name in stopname_map.items()
        if not query or query.lower() in name.lower()
    ]
    if distances is not None:
        entries.sort(key=lambda item: distances.get(item[0], math.inf))

    if not entries:
        print(Fore.YELLOW + "No stops matched.")
        return

    print(Fore.CYAN + Style.BRIGHT + f"{len(entries)} stops" +
          (" (nearest first)" if distances is not None else ""))

    col_names = ["Code", "Stop Name", "Distance"] if distances is not None else ["Code", "Stop Name"]
    col_widths = [6, 32, 10] if distances is not None else [6, 32]
    header = f"|{col_names[0]:<{col_widths[0]}}|{col_names[1]:<{col_widths[1]}}"
    if distances is not None:
        header += f"|{col_names[2]:<{col_widths[2]}}"
    print(Fore.YELLOW + Style.BRIGHT + header)

    for code, name in entries:
        row = f"|{code:<{col_widths[0]}}|{name[:col_widths[1]]:<{col_widths[1]}}"
        if distances is not None:
            distance = distances.get(code)
            dist_str = format_distance(distance) if distance is not None else "-"
            row += f"|{dist_str:<{col_widths[2]}}"
        print(Fore.GREEN + Back.BLACK + Style.BRIGHT + row)


def print_nearby_stops(stops_with_distance):
    """
    Print stops with their distances in a formatted table.
    stops_with_distance: list of (stop_dict, distance_in_meters) tuples
    """
    init(autoreset=True)
    col_names = ["Code", "Stop Name", "Lines", "Distance"]
    col_widths = [6, 24, 22, 10]
    
    print(Fore.CYAN + Style.BRIGHT + f"Found {len(stops_with_distance)} nearby stops:")
    print(Fore.YELLOW + Style.BRIGHT + f"|{col_names[0]:<{col_widths[0]}}|{col_names[1]:<{col_widths[1]}}|{col_names[2]:<{col_widths[2]}}|{col_names[3]:<{col_widths[3]}}")
    
    for stop, distance in stops_with_distance:
        code = str(stop['code'])
        name = stop['name'][:col_widths[1]]
        lines = ",".join(str(line) for line in stop.get('lineCodes', [])) or "-"
        if len(lines) > col_widths[2]:
            lines = lines[:col_widths[2]].rsplit(',', 1)[0] + "+"
        dist_str = format_distance(distance)

        print(Fore.GREEN + Back.BLACK + Style.BRIGHT + f"|{code:<{col_widths[0]}}|{name:<{col_widths[1]}}|{lines:<{col_widths[2]}}|{dist_str:<{col_widths[3]}}")


def compute_stop_distances(user_lat, user_lon, stops=None):
    """
    Return a dict mapping stop code to distance in meters from the user.
    Stops with missing or invalid coordinates are omitted.
    """
    if stops is None:
        stops = fetch_stops_data()

    distances = {}
    for stop in stops:
        try:
            distances[str(stop['code'])] = haversine_distance(
                user_lat, user_lon,
                float(stop['latitude']), float(stop['longitude'])
            )
        except (KeyError, ValueError, TypeError):
            # Skip stops with invalid coordinates
            continue
    return distances


def find_nearby_stops(max_distance_meters, user_lat=None, user_lon=None):
    """
    Find stops within max_distance_meters of user's location.
    Returns list of (stop, distance) tuples sorted by distance.
    """
    # Get user location
    if user_lat is None or user_lon is None:
        location = get_user_location()
        if location is None:
            print(Fore.RED + "Error: Could not determine your location.")
            print("Make sure Termux-API is installed and location permission is granted, "
                  "or pass --lat and --lon.")
            sys.exit(1)
        user_lat, user_lon = location
    
    print(Fore.CYAN + f"Your location: {user_lat:.6f}, {user_lon:.6f}")
    
    # Fetch all stops data and calculate distances
    stops = fetch_stops_data()
    distances = compute_stop_distances(user_lat, user_lon, stops=stops)
    
    nearby_stops = [
        (stop, distances[str(stop['code'])])
        for stop in stops
        if distances.get(str(stop['code']), math.inf) <= max_distance_meters
    ]
    
    # Sort by distance
    nearby_stops.sort(key=lambda item: item[1])
    
    return nearby_stops


def load_bookmarks():
    """Load bookmarked stops from file."""
    if os.path.exists(BOOKMARKS_FILE):
        try:
            with open(BOOKMARKS_FILE, encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"Warning: Could not read bookmarks file: {e}", file=sys.stderr)
    return []


def save_bookmarks(bookmarks):
    """Save bookmarked stops to file."""
    try:
        with open(BOOKMARKS_FILE, 'w', encoding='utf-8') as f:
            json.dump(bookmarks, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error saving bookmarks: {e}", file=sys.stderr)
        sys.exit(1)


def add_bookmark(stop_code):
    """Add a stop to bookmarks."""
    bookmarks = load_bookmarks()
    if stop_code in bookmarks:
        print(Fore.YELLOW + f"Stop {stop_code} is already bookmarked.")
        return
    bookmarks.append(stop_code)
    save_bookmarks(bookmarks)
    print(Fore.GREEN + f"Added stop {stop_code} to bookmarks.")


def list_bookmarks():
    """List all bookmarked stops with their names."""
    init(autoreset=True)
    bookmarks = load_bookmarks()
    if not bookmarks:
        print(Fore.YELLOW + "No bookmarked stops yet. Use 'citybus bookmark add <stop_code>' to add one.")
        return
    
    # Fetch stop names
    stopname_map = fetch_stop_to_name_map()
    
    col_names = ["Code", "Stop Name"]
    col_widths = [6, 40]
    print(Fore.CYAN + Style.BRIGHT + "Bookmarked Stops:")
    print(Fore.YELLOW + Style.BRIGHT + f"|{col_names[0]:<{col_widths[0]}}|{col_names[1]:<{col_widths[1]}}")
    
    for code in bookmarks:
        name = stopname_map.get(str(code), "Unknown")
        print(Fore.GREEN + Back.BLACK + Style.BRIGHT + f"|{str(code):<{col_widths[0]}}|{name[:col_widths[1]]:<{col_widths[1]}}")


KNOWN_COMMANDS = ('stop', 'day', 'bookmark', 'near')


def normalize_args(argv):
    """
    Allow a bare stop code so `citybus 234` works.
    Rewrites it to the equivalent `--stop 234`.
    """
    if not argv or argv[0] in KNOWN_COMMANDS:
        return argv
    if not re.fullmatch(r'\d+', argv[0]):
        return argv
    if any(arg == '--stop' or arg.startswith('--stop=') for arg in argv):
        return argv
    return ['--stop', argv[0], *argv[1:]]


def main():
    init(autoreset=True)
    parser = argparse.ArgumentParser(
        description="Get Patras CityBus times for a stop and day.",
        epilog="""
Examples:
  citybus 234          live times for stop 234
  citybus              live times for your default stop
  citybus 234 -d 3     timetable for stop 234 on Wednesday
  citybus --sched      timetable for your default stop

Notes:
- Live times are shown by default, and require internet
- Greek characters (UTF-8) supported
- If the API is unavailable, the script falls back to archived data (debug mode)
        """,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    config = load_config()
    
    # Create subparsers for commands
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # Stop subcommand
    stop_parser = subparsers.add_parser('stop', help='Manage default stop')
    stop_subparsers = stop_parser.add_subparsers(dest='stop_action', help='Stop actions')
    
    # stop default
    stop_default_parser = stop_subparsers.add_parser('default', help='Set default stop')
    stop_default_parser.add_argument('stop_code', type=int, help='Stop code to set as default')
    
    # Day subcommand
    day_parser = subparsers.add_parser('day', help='Manage default day')
    day_subparsers = day_parser.add_subparsers(dest='day_action', help='Day actions')
    
    # day default
    day_default_parser = day_subparsers.add_parser('default', help='Set default day')
    day_default_parser.add_argument('day_number', type=str, help='Day number (0=Sunday, ..., 6=Saturday) or "today"')
    
    # Bookmark subcommand
    bookmark_parser = subparsers.add_parser('bookmark', help='Manage bookmarked stops')
    bookmark_subparsers = bookmark_parser.add_subparsers(dest='bookmark_action', help='Bookmark actions')
    
    # bookmark add
    bookmark_add_parser = bookmark_subparsers.add_parser('add', help='Add a stop to bookmarks')
    bookmark_add_parser.add_argument('stop_code', type=int, help='Stop code to bookmark')
    
    # bookmark list (default when just 'bookmark' is used)
    bookmark_list_parser = bookmark_subparsers.add_parser('list', help='List all bookmarked stops')
    
    # Near subcommand
    near_parser = subparsers.add_parser('near', help='Find stops near your location')
    near_parser.add_argument('distance', type=int, help='Maximum distance in meters')
    near_parser.add_argument('--lat', type=float, help='Your latitude (optional, will auto-detect if not provided)')
    near_parser.add_argument('--lon', type=float, help='Your longitude (optional, will auto-detect if not provided)')
    
    # Main arguments (for default behavior)
    parser.add_argument('--stop', type=int, default=config['stop'], help=f'Stop ID (default: {config["stop"]})')
    parser.add_argument('-d', '--day', type=int, default=None, help='Show the timetable for this day instead of live times (0=Sunday, ..., 6=Saturday)')
    parser.add_argument('--sched', action='store_true', help='Show the timetable instead of live times')
    parser.add_argument('-l', '--live', action='store_true', help='Show live bus times (this is the default)')
    parser.add_argument('--names', nargs='?', const=True, default=False, help='Print the stop code-to-name map. Filter by substring if given')

    args = parser.parse_args(normalize_args(sys.argv[1:]))

    if args.day is not None and not 0 <= args.day <= 6:
        parser.error("--day must be between 0 (Sunday) and 6 (Saturday)")

    # Handle stop command
    if args.command == 'stop':
        if args.stop_action == 'default':
            set_default_stop(args.stop_code)
        return
    
    # Handle day command
    if args.command == 'day':
        if args.day_action == 'default':
            set_default_day(args.day_number)
        return

    # Handle bookmark command
    if args.command == 'bookmark':
        if args.bookmark_action == 'add':
            add_bookmark(args.stop_code)
        elif args.bookmark_action == 'list':
            list_bookmarks()
        else:
            # Default to list when just 'bookmark' is used
            list_bookmarks()
        return

    # Handle near command
    if args.command == 'near':
        # Validate that both lat and lon are provided together or neither
        if (args.lat is None) != (args.lon is None):
            print(Fore.RED + "Error: Both --lat and --lon must be provided together, or neither.")
            sys.exit(1)
        
        nearby_stops = find_nearby_stops(args.distance, args.lat, args.lon)
        
        if not nearby_stops:
            print(Fore.YELLOW + f"No stops found within {args.distance}m of your location.")
        else:
            print_nearby_stops(nearby_stops)
        return

    # Handle --names flag
    if args.names:
        location = get_user_location()
        distances = None
        if location:
            stops = fetch_stops_data()
            stopname_map = {str(stop['code']): stop['name'] for stop in stops}
            distances = compute_stop_distances(location[0], location[1], stops=stops)
        else:
            stopname_map = fetch_stop_to_name_map()
        query = args.names if isinstance(args.names, str) else None
        print_stopname_map(stopname_map, query=query, distances=distances)
        return

    # Default behavior: live by default, timetable when a day or --sched is given
    scheduled = args.day is not None or args.sched
    if args.live or not scheduled:
        bus_times = fetch_bus_times_live(args.stop)
        print_bus_times(bus_times, stop_code=args.stop)
    else:
        day = args.day if args.day is not None else config['day']
        bus_times = fetch_bus_times(args.stop, day)
        print_bus_times(bus_times)

if __name__ == "__main__":
    # Set UTF-8 encoding for stdout on Windows
    if sys.platform == "win32":
        import codecs
        sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())
    main()