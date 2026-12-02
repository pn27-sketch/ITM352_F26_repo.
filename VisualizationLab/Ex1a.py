import matplotlib.pyplot as plt

x_values = [1, 2, 3, 4, 5]
y_values = [2, 4, 3, 5, 7]

plt.plot(x_values, y_values, label="First data set")
plt.scatter(x_values, y_values, label="First data points")

x_values_2 = [1, 2, 3, 4, 5]
y_values_2 = [1, 3, 2, 4, 6]
plt.plot(x_values_2, y_values_2, label="Second data set")

plt.title("Line and Scatter Plot")
plt.xlabel("X values")
plt.ylabel("Y values")
plt.legend()
plt.show()