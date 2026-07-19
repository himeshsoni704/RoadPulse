import re
with open("requirements.txt", "r") as f:
    lines = f.readlines()
with open("requirements.txt", "w") as f:
    for line in lines:
        if "==" in line or ">=" in line:
            pkg = re.split(r"==|>=", line)[0].strip()
            f.write(pkg + "\n")
        else:
            f.write(line)
