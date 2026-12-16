# playwright-test-agents
Testing framework using playwright test agents (Planner, generator and healer) in TS.

## AI Workflow and Framework

### What we have
- User story
- Application

### Workflow by phase

#### 1. Requirement review, test strategy, test planning, test infrastructure
- **Test Agent – Planner:** Based on the user story, it creates the test plan.

#### 2. Test design and analysis (what you need for testing), automation architecture
- **Hook: Setup**
  - Install dependencies (Playwright)
  - Initialise the git repo
  - Project scaffolding
- **Skill 0:** Establish test designs, coding standards, principles and framework.
- **Skill 1:** Feature file creation from the test plan (created by the Planner agent).
- **Skill 2:** Page Object Model (POM) – Playwright MCP will do this.
- **Hook / Skill:** Fixtures and utilities.

#### 3. Test script generation
- **Test Agent – Generator** creates the test scripts.

#### 4. Debugging
- **Test Agent – Healer** debugs and fixes failing tests.

#### 5. Reporting
- **Hook: Reports**
