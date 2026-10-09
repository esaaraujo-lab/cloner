import os, shutil

base_dir = os.path.abspath(os.path.dirname(__file__))
src_dir = os.path.join(base_dir, 'src')
dst_dir = os.path.join(base_dir, 'dst')

os.makedirs(src_dir, exist_ok=True)
os.makedirs(dst_dir, exist_ok=True)
# create a test file
test_file = os.path.join(src_dir, 'test.txt')
with open(test_file, 'w') as f:
    f.write('Hello from source')
# copy file
shutil.copy(test_file, dst_dir)
print('Copy completed. File exists in destination:', os.path.exists(os.path.join(dst_dir, 'test.txt')))
