# Scenarios from non-functional types

Read this when the scenario file is API, security, performance, accessibility, usability or compatibility.

The same columns apply, and each condition is still one case. These scenario files already have a `Category` column (for example Error messages, Keyboard, Load, Browser). It stays as the category of every case of that scenario, so do not add a Happy path or Negative column. Show the kind of condition in the Test Case Title instead. These scenarios carry an extra element in the scenario (a workflow, threat, workload, assistive technology, tier or task). Carry it into the cases as follows:

- **API:** a scenario is a workflow across calls. Preconditions hold auth and data state. Test data holds method, endpoint, headers and body for the call under test. Steps send the requests in the workflow's order. Expected result gives the status code and response fields
- **Security:** a scenario is a threat to an asset of the feature. Preconditions hold the role and session state. Steps describe the input or action under test, one attack technique per case. Expected result gives the refusal, the status and what must not be exposed. Name the attack input only as far as the case needs to define the check
- **Performance:** a scenario is a journey under a kind of load. Test data holds the load profile, data volume and environment from the plan. Expected result holds the plan's thresholds. If the plan sets none, mark the case "(gap)" and say so in the reply
- **Accessibility:** a scenario is a key flow with an assistive technology. Preconditions hold the assistive technology, browser and WCAG level. Expected result holds the observable criterion, such as the WCAG success criterion
- **Usability:** a scenario is a user task. Preconditions hold the user profile. Expected result holds the observable measure, such as task completion, the next step being stated, or the plan's error or time limit
- **Compatibility:** a scenario is a flow against a tier of platforms. Each platform or setting in the tier is its own case. Preconditions hold the device, browser or operating system and version. Expected result holds the observable outcome of the flow on that platform
