import os
import shutil
import argparse

def get_directory_size(directory):
    """Calculate the size of a directory in MB."""
    total_size = 0
    for dirpath, _, filenames in os.walk(directory):
        for f in filenames:
            fp = os.path.join(dirpath, f)
            if os.path.exists(fp):
                total_size += os.path.getsize(fp)
    return total_size / (1024 * 1024)  # Convert to MB

def clear_directory_contents(directory):
    """Delete all contents of a directory without deleting the directory itself."""
    try:
        for item in os.listdir(directory):
            item_path = os.path.join(directory, item)
            if os.path.isfile(item_path):
                os.remove(item_path)
            elif os.path.isdir(item_path):
                shutil.rmtree(item_path)
        return True
    except Exception as e:
        print(f"Error clearing {directory}: {str(e)}")
        return False

def clear_morgue_directories(verbose):
    """Clear contents of all morgue directories in specific browser paths."""
    home_dir = os.path.expanduser("~")
    target_paths = [
        os.path.join(home_dir, ".local", "share", "ice", "firefox"),
        os.path.join(home_dir, ".librewolf")
    ]

    total_deleted = 0
    cleared_dirs = []

    for base_path in target_paths:
        if not os.path.exists(base_path):
            if verbose:
                print(f"Skipping non-existent path: {base_path}")
            continue

        if verbose:
            print(f"Searching for morgue directories in: {base_path}")
        for dirpath, dirnames, filenames in os.walk(base_path):
            if 'morgue' in dirnames:
                morgue_path = os.path.join(dirpath, 'morgue')
                if os.path.isdir(morgue_path):
                    dir_size = get_directory_size(morgue_path)
                    if clear_directory_contents(morgue_path):
                        total_deleted += dir_size
                        cleared_dirs.append(morgue_path)
                        if verbose:
                            print(f"Cleared morgue directory: {morgue_path} ({dir_size:.2f}MB)")

    return total_deleted, cleared_dirs

def search_and_clear_directories(search_term, ignored_folders, verbose):
    """Search for directories containing the search term and clear their contents."""
    total_deleted_size = 0
    cleared_directories = []
    home_dir = os.path.expanduser("~")
    directories_to_clear = []

    search_dirs = [
        home_dir,
        os.path.join(home_dir, ".var", "app")
    ]

    for search_dir in search_dirs:
        if not os.path.exists(search_dir):
            if verbose:
                print(f"Skipping non-existent path: {search_dir}")
            continue

        for dirpath, dirnames, filenames in os.walk(search_dir):
            # Exclude specified directories
            dirnames[:] = [d for d in dirnames if d not in ignored_folders]

            for dirname in dirnames:
                full_path = os.path.join(dirpath, dirname)
                if full_path in [
                    os.path.join(home_dir, ".cache", "antidote"),
                    os.path.join(home_dir, ".librewolf"),
                    os.path.join(home_dir, ".local", "share", "ice", "firefox")
                ]:
                    if verbose:
                        print(f"Skipping protected directory: {full_path}")
                    continue

                if search_term in dirname.lower():
                    dir_size = get_directory_size(full_path)

                    if dir_size >= 4:  # Only clear directories >= 4MB
                        directories_to_clear.append((full_path, dir_size))

    directories_to_clear.sort(key=lambda x: x[1])

    for full_path, dir_size in directories_to_clear:
        if clear_directory_contents(full_path):
            cleared_directories.append(full_path)
            total_deleted_size += dir_size
            if verbose:
                print(f"Cleared contents of: {full_path} ({dir_size:.2f}MB)")

    return total_deleted_size, cleared_directories

def main():
    parser = argparse.ArgumentParser(description="Clear specified directories and their contents.")
    parser.add_argument('-v', '--verbose', action='store_true', help="Show detailed output.")
    args = parser.parse_args()

    ignored_folders = [
        "pycache", ".git", ".svn", "node_modules", "venv"
    ]

    print("\n== Clearing morgue directories in browser paths ==")
    total_morgue_cleared, morgue_dirs = clear_morgue_directories(args.verbose)

    print(f"\nTotal size cleared from morgue directories: {total_morgue_cleared:.2f}MB")

    print("\n== Searching for cache directories ==")
    total_cache_cleared, cache_dirs = search_and_clear_directories("cache", ignored_folders, args.verbose)

    print(f"\nTotal size cleared from cache directories: {total_cache_cleared:.2f}MB")

    total_cleared = total_morgue_cleared + total_cache_cleared
    print(f"\n== Total size cleared: {total_cleared:.2f}MB ==")
    print("Cleanup completed.")

if __name__ == "__main__":
    main()
