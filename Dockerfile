FROM python:3.9-slim

# Install system dependencies for face-recognition and dlib
RUN apt-get update && apt-get install -y \
    build-essential \
    cmake \
    libopenblas-dev \
    liblapack-dev \
    libx11-dev \
    && rm -rf /var/lib/apt/lists/*

# Set the working directory in the container
WORKDIR /code

# Copy the requirements file into the container
COPY ./requirements.txt /code/requirements.txt

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade -r /code/requirements.txt

# Copy the rest of your application code
COPY . .

# Set the command to run your FastAPI app
# Make sure to point to your main app file (app/main.py)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860"]