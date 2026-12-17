# Welcome to Citation Audit
 
This README covers the **startup instructions** and gives a more **in-depth view** of the system. The instructions assume that you are in the directory where this README file is located.
 
Each of the three branches also has its own README with more specific information.
 
## Preparation
 
The program has three branches, each with its own dependencies. Follow these steps to get everything ready to run.
 
1. Make sure `Node.js` and `Python` are installed on your machine.
2. Install the dependencies for all three branches:
 
   ```bash
   cd aca-server
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   deactivate
   cd ..
 
   cd aca-website
   npm install
   cd ..
 
   cd ai-agent
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   deactivate
   cd ..
   ```
 
3. Configure the AI agent with your providers and API keys. Provider-specific settings go in the `config.toml` file inside the `ai-agent` folder. For a detailed guide on setting up a local model or adding a provider key, see the README in that folder.
 
## Startup
 
Once the preparation is done, run `start.bat`. This starts all three branches individually, each in its own terminal.
 
## Lastly
 
Once the app is running, open it in your browser at the configured address. By default, this is http://localhost:5173/.