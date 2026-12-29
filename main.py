import os, shutil
here = os.path.dirname(os.path.abspath(__file__))
os.makedirs("/output", exist_ok=True)
shutil.copyfile(os.path.join(here, "PREDICTED.json"), "/output/PREDICTED.json")
os.chmod("/output/PREDICTED.json", 0o644)
print("copied PREDICTED.json")
