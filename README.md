# Patras CityBus CLI

CLI for accessing Patras city bus information using the CityBus API.

## Installation

### Termux (Android Devices)
Install Termux. **For GPS-based stop search functionality, install Termux and Termux-API from F-Droid instead of the Play Store.**

1. **Termux Environment Setup**:

```bash
termux-setup-package-manager  # Configure package repositories
termux-setup-storage          # Grant storage access permissions
termux-location               # Enable location services (for GPS features)
```

2. **Install Dependencies**:

```bash
pkg install git     # Cloning the repository
pkg install python  # Python interpreter
```

3. **Clone Repository**

4. **Install Python Dependencies**:

```bash
pip install -r requirements.txt  # Install required Python packages
```

5. **Set Up Alias** - Make the command globally accessible:

```bash
chmod +x alias.sh  # Make the alias script executable
./alias.sh         # Run the alias setup script
```

Now you can use `citybus` as a command from any directory in Termux

## Usage

Live times are the default, and the stop code can be passed on its own:

```bash
citybus 214          # live times for stop 214
citybus              # live times for your default stop
citybus 214 -d 3     # timetable for stop 214 on Wednesday
citybus --sched      # timetable for your default stop
```

`--live` and `--stop 214` still work if you prefer the long form.

Other commands:

```bash
citybus stop default 214    # remember a default stop
citybus day default today   # reset the default day to today
citybus near 500            # stops within 500m (Termux location)
citybus bookmark add 214    # save a stop
citybus bookmark            # list saved stops
citybus --names πλατεία     # find stops by name
```

