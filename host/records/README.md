The host's own copy of the 8 delivered emails and of the customer, order, invoice and product lists (all invented).

The agent works on `agent-workspace/`, which its sandbox can write to. So the sender never trusts that copy: it reads who wrote
each email, and which data belongs to whom, from here. The sandbox cannot see or change this folder.
