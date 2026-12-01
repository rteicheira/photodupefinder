"""Double-click (or use the shortcut Setup makes) to start Photo Dupe Finder without a console."""
import multiprocessing
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from photodupe.gui import main
    main()
