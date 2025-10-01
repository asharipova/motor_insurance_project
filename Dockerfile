# Base image, slim version
FROM python:3.11-slim

# Starting directory inside the container
WORKDIR /code

# Copy the requirements file into the working directory
COPY ./requirements.txt ./
# --no-cache-dir as Docker has its own cache
RUN pip install --no-cache-dir --upgrade -r requirements.txt

# Copy the code
COPY ./src ./src
# Specify the entry command
ENTRYPOINT ["python", "src/main.py"]