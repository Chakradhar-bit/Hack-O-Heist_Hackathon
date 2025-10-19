from flask import Flask
import logging

# Set up logging
logging.basicConfig(level=logging.DEBUG)

app = Flask(__name__)

@app.route('/')
def hello():
    app.logger.info('Homepage was accessed')
    return 'Hello, World! Flask is working!'

if __name__ == '__main__':
    print("=== Starting minimal Flask test server ===")
    print("Try accessing: http://localhost:3000")
    print("Press Ctrl+C to quit")
    app.run(host='localhost', port=3000)