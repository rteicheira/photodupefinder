import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from photodupe.gui import main
    main()
