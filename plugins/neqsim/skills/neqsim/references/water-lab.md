# Where does the water go?

Practice interpreting phase mole fractions and testing an equilibrium model.
Use a one-mole feed with 0.90 mol methane and 0.10 mol water at 40 bara.
Use NeqSim SRK-CPA (Statoil), mixing rule 10, with multiphase checking.

1. Predict what happens to gas water content at 20, 25 and 30 °C.
2. Run the lab with the session Python environment using
   `python scripts/water_lab.py worked` from the writable skill directory.
3. Open worked/results.json. Reconstruct the water feed from the two phase
   amounts and compositions. Explain why 10 mol% feed water differs from the
   gas measurement. Convert wet gas water mole fractions to molar ppm.
4. Test the prediction against worked/water.svg. Determine the ratio of
   dissolved methane to total inlet methane at 25 °C. What measurement would
   you need to assess the predicted gas water content independently?

Open worked/solution.md after completing the balance. The script uses the
same input as the session flash with temperature varied in one JVM.
